from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from src.config import settings
from src.database import db


def extract_article_slug(url_or_slug: str | None) -> str | None:
    """Extrai o slug do artigo a partir de uma URL https://comparadois.com.br/artigos/<slug> ou slug puro."""
    if not url_or_slug:
        return None
    raw = url_or_slug.strip().rstrip("/")
    if not raw:
        return None
    if raw.startswith("http"):
        parsed = urlparse(raw)
        m = re.match(r"^/artigos/([^/?#]+)", parsed.path)
        return m.group(1).strip() if m else None
    if raw.startswith("/artigos/"):
        return raw.split("/artigos/", 1)[1].split("?")[0].strip("/") or None
    if re.match(r"^[a-z0-9-]+$", raw):
        return raw
    return None


def update_article_youtube_url(article_url_or_slug: str, youtube_url: str) -> dict[str, Any]:
    """Atualiza a coluna youtube_url na tabela public.articles do site ComparaDois."""
    slug = extract_article_slug(article_url_or_slug)
    if not slug:
        return {"updated": False, "reason": f"Slug de artigo inválido: {article_url_or_slug}"}

    if not settings.site_database_url:
        db.log(
            "site_sync",
            f"SITE_DATABASE_URL não configurada; artigo '{slug}' não foi atualizado.",
            level="WARNING",
        )
        return {"updated": False, "reason": "SITE_DATABASE_URL não configurada"}

    try:
        import psycopg

        with psycopg.connect(settings.site_database_url, connect_timeout=10) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE public.articles
                    SET youtube_url = %s, updated_at = NOW()
                    WHERE slug = %s
                    RETURNING id, slug, title, youtube_url
                    """,
                    (youtube_url.strip(), slug),
                )
                row = cur.fetchone()
            conn.commit()

        if not row:
            db.log(
                "site_sync",
                f"Artigo '{slug}' não encontrado na tabela public.articles do site.",
                level="WARNING",
                details={"slug": slug, "youtube_url": youtube_url},
            )
            return {"updated": False, "reason": f"Artigo '{slug}' não encontrado no banco"}

        result = {
            "updated": True,
            "id": row[0],
            "slug": row[1],
            "title": row[2],
            "youtube_url": row[3],
        }
        db.log(
            "site_sync",
            f"Artigo '{row[1]}' atualizado no site com o vídeo {row[3]}",
            details=result,
        )
        return result
    except Exception as exc:
        db.log(
            "site_sync",
            f"Erro ao atualizar youtube_url do artigo '{slug}': {exc}",
            level="ERROR",
        )
        return {"updated": False, "reason": str(exc)}
