from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from src.config import settings
from src.publishers.base import BasePublisher, PublishResult


class InstagramPublisher(BasePublisher):
    """Publicador oficial via Meta Graph API (Instagram Content Publishing API)."""

    platform_name = "instagram"

    @property
    def base_api(self) -> str:
        return f"https://graph.facebook.com/{settings.meta_graph_version}"

    def is_configured(self) -> bool:
        return bool(
            settings.meta_access_token
            and settings.instagram_business_account_id
            and settings.public_media_base_url
        )

    def _build_public_media_url(self, slug: str, file_path: str, force_jpeg: bool = False) -> str:
        base = settings.public_media_base_url.rstrip("/")
        p = Path(file_path)
        if force_jpeg and p.suffix.lower() not in (".jpg", ".jpeg"):
            return f"{base}/{quote(slug)}/ig-jpeg/{quote(p.name)}.jpg"
        return f"{base}/{quote(slug)}/{quote(p.name)}"

    @staticmethod
    def _raise_with_meta_detail(res: httpx.Response, step: str) -> None:
        if res.status_code >= 400:
            raise RuntimeError(f"Meta API erro em {step} ({res.status_code}): {res.text}")

    def publish(self, pub: dict[str, Any], dry_run: bool = False) -> PublishResult:
        fmt = pub.get("format", "reels")
        slug = pub["slug"]
        caption = pub.get("caption") or ""
        media_file = pub.get("image_path") if fmt == "feed_image" else pub.get("video_path")

        if not media_file or not Path(media_file).exists():
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error=f"Arquivo de mídia não encontrado para {fmt}: {media_file}",
            )

        if dry_run:
            fake_id = f"ig_dry_{uuid.uuid4().hex[:8]}"
            return PublishResult(
                success=True,
                platform=self.platform_name,
                external_id=fake_id,
                external_url=f"https://www.instagram.com/reel/{fake_id}/",
                is_dry_run=True,
                raw={"format": fmt, "file": media_file},
            )

        if not self.is_configured():
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error=(
                    "Instagram não configurado. Defina META_ACCESS_TOKEN, "
                    "INSTAGRAM_BUSINESS_ACCOUNT_ID e PUBLIC_MEDIA_BASE_URL no .env."
                ),
            )

        try:
            public_url = self._build_public_media_url(
                slug, media_file, force_jpeg=(fmt == "feed_image")
            )
            ig_id = settings.instagram_business_account_id
            token = settings.meta_access_token

            payload: dict[str, Any] = {
                "caption": caption[:2200],
                "access_token": token,
            }
            if fmt == "feed_image":
                payload["image_url"] = public_url
            else:
                payload["media_type"] = "REELS"
                payload["video_url"] = public_url
                payload["share_to_feed"] = "true"
                if pub.get("image_path") and Path(pub["image_path"]).exists():
                    payload["cover_url"] = self._build_public_media_url(
                        slug, pub["image_path"], force_jpeg=True
                    )

            with httpx.Client(timeout=90.0) as client:
                # 1. Criar container de mídia
                create_res = client.post(f"{self.base_api}/{ig_id}/media", data=payload)
                self._raise_with_meta_detail(create_res, "create_media")
                creation_id = create_res.json()["id"]

                # 2. Aguardar processamento (obrigatório para Reels e evita race condition no Feed)
                max_tries = 15 if fmt == "feed_image" else 36
                sleep_sec = 2 if fmt == "feed_image" else 5
                for _ in range(max_tries):
                    status_res = client.get(
                        f"{self.base_api}/{creation_id}",
                        params={"fields": "status_code,status", "access_token": token},
                    )
                    self._raise_with_meta_detail(status_res, "check_status")
                    status_data = status_res.json()
                    code = status_data.get("status_code")
                    if code == "FINISHED":
                        break
                    if code in ("ERROR", "EXPIRED"):
                        raise RuntimeError(f"Erro ao processar mídia no Instagram: {status_data}")
                    time.sleep(sleep_sec)

                # 3. Publicar container
                pub_res = client.post(
                    f"{self.base_api}/{ig_id}/media_publish",
                    data={"creation_id": creation_id, "access_token": token},
                )
                self._raise_with_meta_detail(pub_res, "media_publish")
                media_id = pub_res.json()["id"]

                # 4. Obter permalink
                perma_res = client.get(
                    f"{self.base_api}/{media_id}",
                    params={"fields": "permalink", "access_token": token},
                )
                permalink = (
                    perma_res.json().get("permalink")
                    if perma_res.status_code == 200
                    else f"https://www.instagram.com/"
                )

            return PublishResult(
                success=True,
                platform=self.platform_name,
                external_id=media_id,
                external_url=permalink,
                raw={"creation_id": creation_id, "media_id": media_id},
            )
        except Exception as exc:
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error=str(exc),
            )

    def fetch_metrics(self, external_id: str) -> dict[str, Any]:
        if not self.is_configured() or external_id.startswith("ig_dry_"):
            return {}
        try:
            with httpx.Client(timeout=30.0) as client:
                res = client.get(
                    f"{self.base_api}/{external_id}/insights",
                    params={
                        "metric": "plays,reach,likes,comments,shares,saved",
                        "access_token": settings.meta_access_token,
                    },
                )
                if res.status_code != 200:
                    return {}
                metrics: dict[str, Any] = {}
                for item in res.json().get("data", []):
                    vals = item.get("values", [])
                    if vals:
                        metrics[item["name"]] = vals[0].get("value", 0)
                return metrics
        except Exception:
            return {}
