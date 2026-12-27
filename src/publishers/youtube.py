from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from src.config import BASE_DIR, settings
from src.publishers.base import BasePublisher, PublishResult

YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


class YouTubePublisher(BasePublisher):
    platform_name = "youtube"

    @property
    def secret_path(self) -> Path:
        return BASE_DIR / settings.youtube_client_secret_file

    @property
    def token_path(self) -> Path:
        return BASE_DIR / settings.youtube_token_file

    def is_configured(self) -> bool:
        return self.secret_path.exists() and self.token_path.exists()

    def authenticate_interactive(self) -> Path:
        """Abre o navegador para autenticar via OAuth 2.0 e salvar o refresh token."""
        if not self.secret_path.exists():
            raise FileNotFoundError(
                f"Arquivo OAuth não encontrado em {self.secret_path}. "
                "Baixe no Google Cloud Console (APIs -> YouTube Data API v3 -> OAuth Desktop)."
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(self.secret_path), YOUTUBE_SCOPES)
        creds = flow.run_local_server(port=0)
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        self.token_path.write_text(creds.to_json(), encoding="utf-8")
        return self.token_path

    def _get_service(self):
        creds = Credentials.from_authorized_user_file(str(self.token_path), YOUTUBE_SCOPES)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            self.token_path.write_text(creds.to_json(), encoding="utf-8")
        return build("youtube", "v3", credentials=creds)

    def publish(self, pub: dict[str, Any], dry_run: bool = False) -> PublishResult:
        video_path = pub.get("video_path")
        if not video_path or not Path(video_path).exists():
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error=f"Arquivo de vídeo não encontrado: {video_path}",
            )

        fmt = pub.get("format", "shorts")
        is_long = fmt == "long_video"
        title = (pub.get("title") or pub.get("package_title") or "Comparadois")[:100]
        if not is_long and "#shorts" not in title.lower():
            title = f"{title[:92]} #shorts"
        description = pub.get("caption") or ""
        tags = pub.get("metadata", {}).get("platforms", {}).get("youtube", {}).get("tags", [])
        thumb_path = pub.get("image_path") if is_long else None

        if dry_run:
            fake_id = f"yt_dry_{uuid.uuid4().hex[:8]}"
            watch_url = (
                f"https://www.youtube.com/watch?v={fake_id}"
                if is_long
                else f"https://youtube.com/shorts/{fake_id}"
            )
            return PublishResult(
                success=True,
                platform=self.platform_name,
                external_id=fake_id,
                external_url=watch_url,
                is_dry_run=True,
                raw={"title": title, "video": video_path, "format": fmt, "thumbnail": thumb_path, "tags": tags},
            )

        if not self.is_configured():
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error="YouTube não autenticado. Configure credentials/youtube_client_secret.json e rode 'agency auth-youtube'.",
            )

        try:
            youtube = self._get_service()
            body = {
                "snippet": {
                    "title": title,
                    "description": description,
                    "tags": tags[:15],
                    "categoryId": settings.youtube_category_id,
                    "defaultLanguage": "pt-BR",
                    "defaultAudioLanguage": "pt-BR",
                },
                "status": {
                    "privacyStatus": settings.youtube_default_privacy,
                    "selfDeclaredMadeForKids": False,
                },
            }
            media = MediaFileUpload(video_path, mimetype="video/mp4", resumable=True)
            request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
            response = None
            while response is None:
                _, response = request.next_chunk()

            video_id = response.get("id")

            # Se for vídeo longo e houver thumbnail (1280x720), envia a capa personalizada ao YouTube
            if is_long and video_id and thumb_path and Path(thumb_path).exists():
                try:
                    mime = "image/jpeg" if Path(thumb_path).suffix.lower() in (".jpg", ".jpeg") else "image/png"
                    youtube.thumbnails().set(
                        videoId=video_id,
                        media_body=MediaFileUpload(thumb_path, mimetype=mime),
                    ).execute()
                except Exception:
                    # Não falha a publicação do vídeo caso o canal ainda não tenha permissão de thumbnail customizada
                    pass

            watch_url = (
                f"https://www.youtube.com/watch?v={video_id}"
                if is_long
                else f"https://youtube.com/shorts/{video_id}"
            )
            return PublishResult(
                success=True,
                platform=self.platform_name,
                external_id=video_id,
                external_url=watch_url,
                raw=response,
            )
        except Exception as exc:
            return PublishResult(
                success=False,
                platform=self.platform_name,
                error=str(exc),
            )

    def fetch_metrics(self, external_id: str) -> dict[str, Any]:
        if not self.is_configured() or external_id.startswith("yt_dry_"):
            return {}
        try:
            youtube = self._get_service()
            res = youtube.videos().list(part="statistics", id=external_id).execute()
            items = res.get("items", [])
            if not items:
                return {}
            stats = items[0].get("statistics", {})
            return {
                "views": int(stats.get("viewCount", 0)),
                "likes": int(stats.get("likeCount", 0)),
                "comments": int(stats.get("commentCount", 0)),
            }
        except Exception:
            return {}
