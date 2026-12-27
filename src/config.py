from __future__ import annotations

from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Geral
    agency_name: str = "Agência Comparadois"
    site_url: str = "https://www.comparadois.com.br"
    content_watch_dir: str = r"D:\Projetos\edicao\prontos_para_publicar"
    timezone: str = "America/Sao_Paulo"
    dry_run: bool = True

    # Dashboard
    dashboard_host: str = "127.0.0.1"
    dashboard_port: int = 8088
    dashboard_username: str = "admin"
    dashboard_password: str = ""

    # Google Drive Sync (nuvem / VM)
    enable_gdrive_sync: bool = False
    gdrive_client_secret_file: str = "credentials/youtube_client_secret.json"
    gdrive_token_file: str = "credentials/gdrive_token.json"
    gdrive_watch_folder_id: str = ""
    gdrive_pautas_folder_id: str = ""

    # Banco PostgreSQL do site ComparaDois (para atualizar youtube_url nos artigos)
    site_database_url: str = ""

    # Agendamento
    publish_slots: str = "12:00,18:30,20:30"
    scan_interval_minutes: int = 15
    trends_interval_hours: int = 0
    analytics_report_hour: int = 22

    # Redes habilitadas
    enable_youtube: bool = True
    enable_instagram: bool = True
    enable_facebook: bool = True
    enable_tiktok: bool = True

    # YouTube
    youtube_client_secret_file: str = "credentials/youtube_client_secret.json"
    youtube_token_file: str = "credentials/youtube_token.json"
    youtube_category_id: str = "28"
    youtube_default_privacy: str = "public"

    # Meta (Instagram + Facebook)
    meta_graph_version: str = "v21.0"
    meta_access_token: str = ""
    instagram_business_account_id: str = ""
    facebook_page_id: str = ""
    facebook_page_access_token: str = ""
    public_media_base_url: str = ""

    # TikTok
    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""
    tiktok_redirect_uri: str = "https://comparadois.com.br"
    tiktok_access_token: str = ""
    tiktok_refresh_token: str = ""
    tiktok_post_mode: str = "inbox"

    # Inteligência & IA
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    trends_niches: str = (
        "celular,smartphone,iphone,samsung galaxy,xiaomi,motorola,"
        "notebook,smart tv,fone bluetooth"
    )

    @property
    def data_dir(self) -> Path:
        p = BASE_DIR / "data"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def db_path(self) -> Path:
        return self.data_dir / "agency.db"

    @property
    def pautas_dir(self) -> Path:
        p = self.data_dir / "pautas"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def reports_dir(self) -> Path:
        p = self.data_dir / "reports"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def logs_dir(self) -> Path:
        p = self.data_dir / "logs"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def credentials_dir(self) -> Path:
        p = BASE_DIR / "credentials"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def watch_path(self) -> Path:
        return Path(self.content_watch_dir)

    @property
    def slot_list(self) -> List[str]:
        return [s.strip() for s in self.publish_slots.split(",") if s.strip()]

    @property
    def niche_list(self) -> List[str]:
        return [n.strip() for n in self.trends_niches.split(",") if n.strip()]

    @property
    def enabled_platforms(self) -> List[str]:
        platforms: List[str] = []
        if self.enable_youtube:
            platforms.append("youtube")
        if self.enable_instagram:
            platforms.append("instagram")
        if self.enable_facebook:
            platforms.append("facebook")
        if self.enable_tiktok:
            platforms.append("tiktok")
        return platforms

    def platform_credentials_status(self) -> dict[str, dict]:
        yt_secret = (BASE_DIR / self.youtube_client_secret_file).exists()
        yt_token = (BASE_DIR / self.youtube_token_file).exists()
        ig_ok = bool(
            self.meta_access_token
            and self.instagram_business_account_id
            and self.public_media_base_url
        )
        fb_ok = bool(
            (self.facebook_page_access_token or self.meta_access_token)
            and self.facebook_page_id
        )
        tt_ok = bool(self.tiktok_access_token)
        ai_ok = bool(self.gemini_api_key)
        gd_token = (BASE_DIR / self.gdrive_token_file).exists()
        gd_ok = bool(self.enable_gdrive_sync and self.gdrive_watch_folder_id and gd_token)
        return {
            "youtube": {
                "enabled": self.enable_youtube,
                "configured": yt_secret and yt_token,
                "detail": (
                    "Autenticado via OAuth 2.0"
                    if yt_token
                    else (
                        "Client secret presente; execute 'agency auth-youtube'"
                        if yt_secret
                        else f"Falta {self.youtube_client_secret_file}"
                    )
                ),
            },
            "instagram": {
                "enabled": self.enable_instagram,
                "configured": ig_ok,
                "detail": (
                    "Meta Graph API pronta"
                    if ig_ok
                    else "Falta META_ACCESS_TOKEN, INSTAGRAM_BUSINESS_ACCOUNT_ID ou PUBLIC_MEDIA_BASE_URL"
                ),
            },
            "facebook": {
                "enabled": self.enable_facebook,
                "configured": fb_ok,
                "detail": (
                    "Facebook Pages API pronta"
                    if fb_ok
                    else "Falta FACEBOOK_PAGE_ID ou FACEBOOK_PAGE_ACCESS_TOKEN"
                ),
            },
            "tiktok": {
                "enabled": self.enable_tiktok,
                "configured": tt_ok,
                "detail": (
                    f"TikTok API v2 pronta (modo: {self.tiktok_post_mode})"
                    if tt_ok
                    else "Falta TIKTOK_ACCESS_TOKEN"
                ),
            },
            "gemini_ai": {
                "enabled": True,
                "configured": ai_ok,
                "detail": (
                    f"Gemini conectado ({self.gemini_model})"
                    if ai_ok
                    else "Opcional — usando motor heurístico nativo para pautas"
                ),
            },
            "google_drive": {
                "enabled": self.enable_gdrive_sync,
                "configured": gd_ok,
                "detail": (
                    "Sincronização ativa com Google Drive"
                    if gd_ok
                    else "Opcional — configure GDRIVE_WATCH_FOLDER_ID e rode auth-gdrive"
                ),
            },
        }


settings = Settings()
