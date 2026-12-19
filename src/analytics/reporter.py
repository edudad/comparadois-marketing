from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from src.config import settings
from src.database import db
from src.publishers.dispatcher import PUBLISHERS


def collect_all_metrics() -> int:
    """Atualiza métricas (views, likes, reach, etc.) de todas as publicações reais."""
    updated = 0
    for pkg in db.list_packages():
        for pub in pkg["publications"]:
            if pub["status"] != "published" or not pub.get("external_id"):
                continue
            publisher = PUBLISHERS.get(pub["platform"])
            if not publisher:
                continue
            metrics = publisher.fetch_metrics(pub["external_id"])
            if metrics:
                db.update_publication_metrics(pub["id"], metrics)
                updated += 1
    if updated:
        db.log("analytics", f"Métricas atualizadas para {updated} publicações.")
    return updated


def generate_daily_report() -> Path:
    """Gera relatório executivo diário em Markdown em data/reports/."""
    collect_all_metrics()
    stats = db.get_summary_stats()
    pkgs = db.list_packages()
    briefs = db.list_editorial_briefs(limit=5)
    date_str = datetime.now().strftime("%Y-%m-%d")
    report_path = settings.reports_dir / f"relatorio_{date_str}.md"

    lines = [
        f"# Relatório Diário — {settings.agency_name} ({date_str})",
        "",
        "## Resumo Executivo",
        f"- **Pacotes detectados na pasta de edição:** {stats['packages']}",
        f"- **Publicações reais concluídas:** {stats['published_total']}",
        f"- **Simulações (Dry-Run):** {stats['dry_run_total']}",
        f"- **Na fila / Agendadas:** {stats['scheduled_total']}",
        f"- **Com falha:** {stats['failed_total']}",
        f"- **Tendências analisadas:** {stats['trends_collected']}",
        f"- **Pautas geradas:** {stats['editorial_briefs']}",
        "",
        "## Status dos Pacotes e Links UTM para o Comparadois",
        "",
    ]

    for pkg in pkgs:
        lines.append(f"### {pkg['title']} (`{pkg['slug']}`)")
        for pub in pkg["publications"]:
            m = pub.get("metrics") or {}
            m_str = ", ".join(f"{k}: {v}" for k, v in m.items()) if m else "sem métricas ainda"
            lines.append(
                f"- **{pub['platform'].upper()} ({pub['format']}):** `{pub['status']}` | "
                f"Agendado: {pub.get('scheduled_at') or '-'} | Métricas: {m_str}"
            )
            if pub.get("utm_url"):
                lines.append(f"  - UTM: `{pub['utm_url']}`")
        lines.append("")

    if briefs:
        lines.append("## Top 5 Pautas Recomendadas para Próxima Gravação")
        lines.append("")
        for i, b in enumerate(briefs, start=1):
            lines.append(f"{i}. **{b['title']}** (Score {b['priority_score']}) — _{b['hook']}_")
        lines.append("")

    report_path.write_text("\n".join(lines), encoding="utf-8")
    db.log("analytics", f"Relatório diário gerado em {report_path.name}")
    return report_path
