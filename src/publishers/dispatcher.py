from __future__ import annotations

from typing import Any

from src.config import settings
from src.database import db
from src.integrations.site_articles import update_article_youtube_url
from src.publishers.base import BasePublisher, PublishResult
from src.publishers.facebook import FacebookPublisher
from src.publishers.instagram import InstagramPublisher
from src.publishers.tiktok import TikTokPublisher
from src.publishers.youtube import YouTubePublisher

PUBLISHERS: dict[str, BasePublisher] = {
    "youtube": YouTubePublisher(),
    "instagram": InstagramPublisher(),
    "facebook": FacebookPublisher(),
    "tiktok": TikTokPublisher(),
}


def dispatch_publication(pub_id: int, force_dry_run: bool | None = None) -> PublishResult:
    """Executa uma publicação específica e atualiza o banco de dados."""
    pub = db.get_publication(pub_id)
    if not pub:
        return PublishResult(success=False, platform="unknown", error=f"Publicação #{pub_id} não encontrada.")

    platform = pub["platform"]
    publisher = PUBLISHERS.get(platform)
    if not publisher:
        return PublishResult(success=False, platform=platform, error=f"Plataforma não suportada: {platform}")

    dry_run = settings.dry_run if force_dry_run is None else force_dry_run
    db.update_publication_status(pub_id, "publishing")

    result = publisher.publish(pub, dry_run=dry_run)

    if result.success:
        final_status = "dry_run" if result.is_dry_run else "published"
        db.update_publication_status(
            pub_id,
            status=final_status,
            external_id=result.external_id,
            external_url=result.external_url,
            error_message=None,
            is_dry_run=result.is_dry_run,
            increment_attempts=True,
        )
        db.log(
            "publisher",
            f"[{platform.upper()}] {pub['slug']} ({pub['format']}) -> {final_status}",
            details={"url": result.external_url, "id": result.external_id},
        )
        # Se publicou vídeo real no YouTube e o pacote referencia um artigo do site, atualiza youtube_url no banco do site
        if platform == "youtube" and not result.is_dry_run and result.external_url:
            article_ref = (
                pub.get("metadata", {}).get("article_slug")
                or pub.get("metadata", {}).get("article_url")
                or pub.get("official_url")
            )
            if article_ref and ("/artigos/" in str(article_ref) or pub.get("metadata", {}).get("article_slug")):
                update_article_youtube_url(str(article_ref), result.external_url)
    else:
        db.update_publication_status(
            pub_id,
            status="failed",
            error_message=result.error,
            is_dry_run=dry_run,
            increment_attempts=True,
        )
        db.log(
            "publisher",
            f"[{platform.upper()}] Falha em {pub['slug']}: {result.error}",
            level="ERROR",
        )

    return result


def dispatch_due_publications(force_dry_run: bool | None = None) -> list[dict[str, Any]]:
    """Processa todas as publicações agendadas cujo horário já chegou."""
    due = db.get_due_publications()
    results = []
    for pub in due:
        res = dispatch_publication(pub["id"], force_dry_run=force_dry_run)
        results.append(
            {
                "pub_id": pub["id"],
                "slug": pub["slug"],
                "platform": pub["platform"],
                "format": pub["format"],
                "success": res.success,
                "dry_run": res.is_dry_run,
                "url": res.external_url,
                "error": res.error,
            }
        )
    return results
