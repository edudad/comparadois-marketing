from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from src.config import settings
from src.database import db
from src.scheduler.calendar import (
    get_occupied_package_slots,
    pick_dynamic_slot_for_long_video,
    pick_dynamic_slot_for_package,
)
from src.watcher.parser import parse_content_folder


def compute_next_slot(offset_index: int = 0) -> str:
    """Mantido por compatibilidade; usa o alocador dinâmico semanal."""
    return pick_dynamic_slot_for_package()


def scan_watch_directory(watch_dir: Path | None = None) -> dict[str, Any]:
    """Escaneia a pasta monitorada e agenda cada pacote dinamicamente no cronograma semanal."""
    target = watch_dir or settings.watch_path
    if not target.exists():
        db.log("watcher", f"Pasta monitorada não encontrada: {target}", level="WARNING")
        return {"scanned": 0, "new_packages": 0, "queued_publications": 0}

    scanned = 0
    new_packages = 0
    queued_publications = 0

    occupied_short = get_occupied_package_slots(content_type="short")
    occupied_long = get_occupied_package_slots(content_type="youtube_long")
    folders = sorted([p for p in target.iterdir() if p.is_dir() and not p.name.startswith(".")])
    for folder in folders:
        pkg = parse_content_folder(folder)
        if not pkg:
            continue
        scanned += 1
        pkg_id, is_new = db.upsert_package(pkg)
        if is_new:
            new_packages += 1
            db.log(
                "watcher",
                f"Novo pacote detectado: {pkg['slug']} ({pkg['title']})",
                details={"video": pkg.get("video_path"), "image": pkg.get("image_path")},
            )

        # Verifica se esse pacote já tem um horário definido em alguma publicação existente
        existing_pkg = next((p for p in db.list_packages() if p["id"] == pkg_id), None)
        existing_slot = None
        if existing_pkg:
            for pub in existing_pkg["publications"]:
                if pub.get("scheduled_at"):
                    existing_slot = pub["scheduled_at"]
                    break

        # Todas as redes do MESMO pacote recebem a MESMA data/horário
        platforms_meta = pkg["metadata"]["platforms"]
        content_type = pkg["metadata"].get("content_type", "short")

        # Vídeo longo (16:9 ou >65s): publica SOMENTE no YouTube (1x/sem nas próximas 4 sem; depois 2x/sem)
        if content_type == "youtube_long":
            slot_time = existing_slot or pick_dynamic_slot_for_long_video(occupied=occupied_long)
            if "youtube" in settings.enabled_platforms and pkg.get("video_path"):
                pmeta = platforms_meta.get("youtube")
                if pmeta:
                    before = len(db.get_due_publications("2999-12-31T23:59:59"))
                    db.ensure_publication(
                        package_id=pkg_id,
                        platform="youtube",
                        fmt="long_video",
                        title=pmeta["title"],
                        caption=pmeta["caption"],
                        utm_url=pmeta["utm_url"],
                        scheduled_at=slot_time,
                    )
                    after = len(db.get_due_publications("2999-12-31T23:59:59"))
                    if after > before:
                        queued_publications += 1
            continue

        slot_time = existing_slot or pick_dynamic_slot_for_package(occupied=occupied_short)

        for platform in settings.enabled_platforms:
            pmeta = platforms_meta.get(platform)
            if not pmeta:
                continue

            # Vídeo (Shorts / Reels / TikTok)
            if pkg.get("video_path"):
                fmt = "shorts" if platform == "youtube" else ("reels" if platform in ("instagram", "facebook") else "video")
                before = len(db.get_due_publications("2999-12-31T23:59:59"))
                db.ensure_publication(
                    package_id=pkg_id,
                    platform=platform,
                    fmt=fmt,
                    title=pmeta["title"],
                    caption=pmeta["caption"],
                    utm_url=pmeta["utm_url"],
                    scheduled_at=slot_time,
                )
                after = len(db.get_due_publications("2999-12-31T23:59:59"))
                if after > before:
                    queued_publications += 1

            # Post de imagem no Feed (somente Facebook; no Instagram focamos apenas em Reels/vídeos)
            if pkg.get("image_path") and platform == "facebook":
                before = len(db.get_due_publications("2999-12-31T23:59:59"))
                db.ensure_publication(
                    package_id=pkg_id,
                    platform=platform,
                    fmt="feed_image",
                    title=pmeta["title"],
                    caption=pmeta["caption"],
                    utm_url=pmeta["utm_url"],
                    scheduled_at=slot_time,
                )
                after = len(db.get_due_publications("2999-12-31T23:59:59"))
                if after > before:
                    queued_publications += 1

    return {
        "scanned": scanned,
        "new_packages": new_packages,
        "queued_publications": queued_publications,
    }


class _FolderChangeHandler(FileSystemEventHandler):
    def on_created(self, event):  # type: ignore[override]
        scan_watch_directory()

    def on_moved(self, event):  # type: ignore[override]
        scan_watch_directory()


def start_live_watcher() -> Observer | None:
    """Inicia monitoramento em tempo real via watchdog na pasta prontos_para_publicar."""
    target = settings.watch_path
    if not target.exists():
        return None
    observer = Observer()
    observer.schedule(_FolderChangeHandler(), str(target), recursive=True)
    observer.daemon = True
    observer.start()
    db.log("watcher", f"Monitoramento em tempo real ativo em {target}")
    return observer
