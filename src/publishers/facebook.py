from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import httpx

from src.config import settings
from src.publishers.base import BasePublisher, PublishResult


class FacebookPublisher(BasePublisher):
    """Publicador oficial via Meta Graph API (Facebook Pages Reels & Photos)."""

    platform_name = "facebook"

    @property
    def token(self) -> str:
        return settings.facebook_page_access_token or settings.meta_access_token

    @property
    def base_api(self) -> str:
        return f"https://graph.facebook.com/{settings.meta_graph_version}"

    def is_configured(self) -> bool:
        return bool(self.token and settings.facebook_page_id)

    def publish(self, pub: dict[str, Any], dry_run: bool = False) -> PublishResult:
        fmt = pub.get("format", "reels")
        caption = pub.get("caption") or ""
        media_file = pub.get("image_path") if fmt == "feed_image" else pub.get("video_path")

        if not media_file or not Path(media_file).exists():
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error=f"Arquivo de mídia não encontrado para Facebook ({fmt}): {media_file}",
            )

        if dry_run:
            fake_id = f"fb_dry_{uuid.uuid4().hex[:8]}"
            return PublishResult(
                success=True,
                platform=self.platform_name,
                external_id=fake_id,
                external_url=f"https://www.facebook.com/reel/{fake_id}",
                is_dry_run=True,
                raw={"format": fmt, "file": media_file},
            )

        if not self.is_configured():
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error="Facebook não configurado. Defina FACEBOOK_PAGE_ID e FACEBOOK_PAGE_ACCESS_TOKEN no .env.",
            )

        page_id = settings.facebook_page_id
        try:
            with httpx.Client(timeout=180.0) as client:
                if fmt == "feed_image":
                    with open(media_file, "rb") as fh:
                        res = client.post(
                            f"{self.base_api}/{page_id}/photos",
                            data={"caption": caption, "access_token": self.token},
                            files={"source": (Path(media_file).name, fh, "image/png")},
                        )
                    res.raise_for_status()
                    data = res.json()
                    post_id = data.get("post_id") or data.get("id")
                    return PublishResult(
                        success=True,
                        platform=self.platform_name,
                        external_id=post_id,
                        external_url=f"https://www.facebook.com/{post_id}",
                        raw=data,
                    )

                # Fluxo oficial de 3 etapas para Facebook Page Reels
                # Etapa 1: Iniciar sessão de upload
                init_res = client.post(
                    f"{self.base_api}/{page_id}/video_reels",
                    data={"upload_phase": "start", "access_token": self.token},
                )
                init_res.raise_for_status()
                init_data = init_res.json()
                video_id = init_data["video_id"]
                upload_url = init_data["upload_url"]

                # Etapa 2: Enviar binário do vídeo
                file_bytes = Path(media_file).read_bytes()
                up_res = client.post(
                    upload_url,
                    headers={
                        "Authorization": f"OAuth {self.token}",
                        "offset": "0",
                        "file_size": str(len(file_bytes)),
                    },
                    content=file_bytes,
                )
                up_res.raise_for_status()

                # Etapa 3: Finalizar e publicar o Reel
                fin_res = client.post(
                    f"{self.base_api}/{page_id}/video_reels",
                    data={
                        "upload_phase": "finish",
                        "video_id": video_id,
                        "video_state": "PUBLISHED",
                        "description": caption,
                        "access_token": self.token,
                    },
                )
                fin_res.raise_for_status()
                return PublishResult(
                    success=True,
                    platform=self.platform_name,
                    external_id=video_id,
                    external_url=f"https://www.facebook.com/reel/{video_id}",
                    raw=fin_res.json(),
                )
        except Exception as exc:
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error=str(exc),
            )
