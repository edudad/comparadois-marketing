from __future__ import annotations

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from src.analytics.reporter import generate_daily_report
from src.config import settings
from src.database import db
from src.intelligence.director import generate_editorial_briefs
from src.publishers.dispatcher import dispatch_due_publications
from src.watcher.gdrive_sync import gdrive_sync
from src.watcher.scanner import scan_watch_directory, start_live_watcher


def _sync_and_scan() -> None:
    if settings.enable_gdrive_sync:
        gdrive_sync.sync_incoming_packages()
    scan_watch_directory()


class AgencyScheduler:
    """Orquestrador autônomo: monitora pasta, publica nos slots, analisa tendências e gera relatórios."""

    def __init__(self) -> None:
        self.scheduler = BackgroundScheduler(timezone=settings.timezone)
        self.observer = None
        self.running = False

    def start(self) -> None:
        if self.running:
            return

        # 1. Varredura inicial imediata (Google Drive + pasta local)
        _sync_and_scan()

        # 2. Monitoramento em tempo real (watchdog)
        self.observer = start_live_watcher()

        # 3. Job recorrente de varredura de segurança (Google Drive + pasta local)
        self.scheduler.add_job(
            _sync_and_scan,
            trigger=IntervalTrigger(minutes=settings.scan_interval_minutes),
            id="scan_watch_dir",
            replace_existing=True,
        )

        # 4. Job recorrente de disparo de publicações vencidas (a cada 2 min)
        self.scheduler.add_job(
            dispatch_due_publications,
            trigger=IntervalTrigger(minutes=2),
            id="dispatch_due_pubs",
            replace_existing=True,
        )

        # 5. Radar de tendências + geração de pautas (somente se trends_interval_hours > 0; 0 = manual via botão)
        if settings.trends_interval_hours > 0:
            self.scheduler.add_job(
                generate_editorial_briefs,
                trigger=IntervalTrigger(hours=settings.trends_interval_hours),
                id="trend_radar_briefs",
                replace_existing=True,
            )

        # 6. Relatório executivo diário
        self.scheduler.add_job(
            generate_daily_report,
            trigger=CronTrigger(hour=settings.analytics_report_hour, minute=0),
            id="daily_report",
            replace_existing=True,
        )

        self.scheduler.start()
        self.running = True
        db.log(
            "scheduler",
            f"Agência autônoma iniciada (DRY_RUN={settings.dry_run}, slots={settings.publish_slots}).",
        )

    def stop(self) -> None:
        if self.observer:
            self.observer.stop()
            self.observer.join(timeout=3)
            self.observer = None
        if self.running:
            self.scheduler.shutdown(wait=False)
            self.running = False
            db.log("scheduler", "Agência autônoma encerrada.")

    def list_jobs(self) -> list[dict[str, str]]:
        if not self.running:
            return []
        return [
            {
                "id": j.id,
                "next_run": j.next_run_time.isoformat(timespec="seconds") if j.next_run_time else "-",
            }
            for j in self.scheduler.get_jobs()
        ]


agency_scheduler = AgencyScheduler()
