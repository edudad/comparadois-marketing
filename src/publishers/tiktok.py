from __future__ import annotations

import re
import secrets
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from src.config import BASE_DIR, settings
from src.publishers.base import BasePublisher, PublishResult


def _upsert_env_var(key: str, value: str) -> None:
    env_path = BASE_DIR / ".env"
    text = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
    line = f'{key}="{value}"'
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    if pattern.search(text):
        text = pattern.sub(line, text)
    else:
        text = text.rstrip() + f"\n{line}\n"
    env_path.write_text(text, encoding="utf-8")


class TikTokPublisher(BasePublisher):
    """Publicador oficial via TikTok Content Posting API v2."""

    platform_name = "tiktok"
    api_base = "https://open.tiktokapis.com/v2"

    def is_configured(self) -> bool:
        return bool(settings.tiktok_access_token)

    def build_auth_url(self, scopes: str = "user.info.basic,video.upload") -> str:
        """Gera a URL oficial de autorização OAuth 2.0 do TikTok."""
        params = {
            "client_key": settings.tiktok_client_key,
            "scope": scopes,
            "response_type": "code",
            "redirect_uri": settings.tiktok_redirect_uri,
            "state": secrets.token_urlsafe(12),
        }
        return f"https://www.tiktok.com/v2/auth/authorize/?{urlencode(params)}"

    def exchange_code_for_token(self, code_or_url: str) -> dict[str, Any]:
        """Troca o code (ou URL completa de retorno) por access_token e refresh_token e salva no .env."""
        code = code_or_url.strip()
        if "code=" in code:
            parsed = urlparse(code)
            qs = parse_qs(parsed.query)
            code = qs.get("code", [""])[0]
        if not code:
            raise ValueError("Parâmetro 'code' não encontrado na URL informada.")

        with httpx.Client(timeout=30.0) as client:
            res = client.post(
                f"{self.api_base}/oauth/token/",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data={
                    "client_key": settings.tiktok_client_key,
                    "client_secret": settings.tiktok_client_secret,
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": settings.tiktok_redirect_uri,
                },
            )
            data = res.json()
            if res.status_code != 200 or "access_token" not in data:
                raise RuntimeError(f"Erro ao obter token do TikTok: {data}")

        _upsert_env_var("TIKTOK_ACCESS_TOKEN", data["access_token"])
        if data.get("refresh_token"):
            _upsert_env_var("TIKTOK_REFRESH_TOKEN", data["refresh_token"])
        settings.tiktok_access_token = data["access_token"]
        if data.get("refresh_token"):
            settings.tiktok_refresh_token = data["refresh_token"]
        return data

    def refresh_access_token(self) -> dict[str, Any] | None:
        """Renova o access_token automaticamente usando o refresh_token."""
        if not settings.tiktok_refresh_token:
            return None
        with httpx.Client(timeout=30.0) as client:
            res = client.post(
                f"{self.api_base}/oauth/token/",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data={
                    "client_key": settings.tiktok_client_key,
                    "client_secret": settings.tiktok_client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": settings.tiktok_refresh_token,
                },
            )
            data = res.json()
            if res.status_code == 200 and "access_token" in data:
                _upsert_env_var("TIKTOK_ACCESS_TOKEN", data["access_token"])
                if data.get("refresh_token"):
                    _upsert_env_var("TIKTOK_REFRESH_TOKEN", data["refresh_token"])
                settings.tiktok_access_token = data["access_token"]
                if data.get("refresh_token"):
                    settings.tiktok_refresh_token = data["refresh_token"]
                return data
        return None

    def publish(self, pub: dict[str, Any], dry_run: bool = False) -> PublishResult:
        video_path = pub.get("video_path")
        if not video_path or not Path(video_path).exists():
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error=f"Arquivo de vídeo não encontrado para TikTok: {video_path}",
            )

        caption = (pub.get("caption") or pub.get("title") or "")[:2200]
        mode = settings.tiktok_post_mode.lower()

        if dry_run:
            fake_id = f"tt_dry_{uuid.uuid4().hex[:8]}"
            return PublishResult(
                success=True,
                platform=self.platform_name,
                external_id=fake_id,
                external_url=f"https://www.tiktok.com/@comparadois/video/{fake_id}",
                is_dry_run=True,
                raw={"mode": mode, "file": video_path},
            )

        if not self.is_configured():
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error="TikTok não configurado. Defina TIKTOK_ACCESS_TOKEN no .env.",
            )

        try:
            file_bytes = Path(video_path).read_bytes()
            file_size = len(file_bytes)
            headers = {
                "Authorization": f"Bearer {settings.tiktok_access_token}",
                "Content-Type": "application/json; charset=UTF-8",
            }

            if mode == "direct":
                endpoint = f"{self.api_base}/post/publish/video/init/"
                payload: dict[str, Any] = {
                    "post_info": {
                        "title": caption,
                        "privacy_level": "PUBLIC_TO_EVERYONE",
                        "disable_duet": False,
                        "disable_comment": False,
                        "disable_stitch": False,
                    },
                    "source_info": {
                        "source": "FILE_UPLOAD",
                        "video_size": file_size,
                        "chunk_size": file_size,
                        "total_chunk_count": 1,
                    },
                }
            else:
                # Modo inbox: funciona sem auditoria completa e envia rascunho pronto para o app TikTok
                endpoint = f"{self.api_base}/post/publish/inbox/video/init/"
                payload = {
                    "source_info": {
                        "source": "FILE_UPLOAD",
                        "video_size": file_size,
                        "chunk_size": file_size,
                        "total_chunk_count": 1,
                    }
                }

            with httpx.Client(timeout=180.0) as client:
                init_res = client.post(endpoint, headers=headers, json=payload)
                init_res.raise_for_status()
                init_data = init_res.json()
                err = init_data.get("error", {})
                if err and err.get("code") not in (None, "ok"):
                    raise RuntimeError(f"TikTok API erro: {err}")

                data = init_data.get("data", {})
                publish_id = data["publish_id"]
                upload_url = data["upload_url"]

                up_res = client.put(
                    upload_url,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Range": f"bytes 0-{file_size - 1}/{file_size}",
                        "Content-Length": str(file_size),
                    },
                    content=file_bytes,
                )
                up_res.raise_for_status()

            return PublishResult(
                success=True,
                platform=self.platform_name,
                external_id=publish_id,
                external_url="https://www.tiktok.com/creator-center/content",
                raw=init_data,
            )
        except Exception as exc:
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error=str(exc),
            )
