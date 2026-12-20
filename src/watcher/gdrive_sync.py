from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

from src.config import BASE_DIR, settings
from src.database import db

GDRIVE_SCOPES = [
    "https://www.googleapis.com/auth/drive",
]
FOLDER_MIME = "application/vnd.google-apps.folder"


class GoogleDriveSync:
    """Sincroniza pacotes do Google Drive para a pasta local e envia pautas/relatórios de volta."""

    @property
    def secret_path(self) -> Path:
        return BASE_DIR / settings.gdrive_client_secret_file

    @property
    def token_path(self) -> Path:
        return BASE_DIR / settings.gdrive_token_file

    def is_configured(self) -> bool:
        return bool(
            settings.enable_gdrive_sync
            and settings.gdrive_watch_folder_id
            and self.token_path.exists()
        )

    def authenticate_interactive(self) -> Path:
        if not self.secret_path.exists():
            raise FileNotFoundError(
                f"Client secret OAuth não encontrado em {self.secret_path}. "
                "Pode reutilizar o mesmo JSON do Google Cloud (credentials/youtube_client_secret.json) "
                "ativando a 'Google Drive API' no projeto."
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(self.secret_path), GDRIVE_SCOPES)
        creds = flow.run_local_server(port=0)
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        self.token_path.write_text(creds.to_json(), encoding="utf-8")
        return self.token_path

    def _get_service(self):
        creds = Credentials.from_authorized_user_file(str(self.token_path), GDRIVE_SCOPES)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            self.token_path.write_text(creds.to_json(), encoding="utf-8")
        return build("drive", "v3", credentials=creds)

    def _list_children(self, service, folder_id: str) -> list[dict[str, Any]]:
        q = f"'{folder_id}' in parents and trashed = false"
        res = (
            service.files()
            .list(
                q=q,
                fields="files(id, name, mimeType, size, modifiedTime, md5Checksum)",
                pageSize=100,
            )
            .execute()
        )
        return res.get("files", [])

    @staticmethod
    def _local_md5(path: Path) -> str:
        h = hashlib.md5()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def _download_file(self, service, file_id: str, dest_path: Path) -> None:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
        request = service.files().get_media(fileId=file_id)
        with io.FileIO(tmp_path, "wb") as fh:
            downloader = MediaIoBaseDownload(fh, request, chunksize=5 * 1024 * 1024)
            done = False
            while not done:
                _, done = downloader.next_chunk()
        tmp_path.replace(dest_path)

    def sync_incoming_packages(self) -> dict[str, int]:
        """Baixa subpastas novas de prontos_para_publicar do Google Drive para o diretório local."""
        if not self.is_configured():
            return {"folders_checked": 0, "files_downloaded": 0}

        try:
            service = self._get_service()
            watch_dir = settings.watch_path
            watch_dir.mkdir(parents=True, exist_ok=True)

            subfolders = [
                f
                for f in self._list_children(service, settings.gdrive_watch_folder_id)
                if f.get("mimeType") == FOLDER_MIME
            ]

            downloaded = 0
            for sf in subfolders:
                slug = Path(sf["name"]).name
                if slug.startswith("."):
                    continue
                target_folder = watch_dir / slug
                remote_files = [
                    f
                    for f in self._list_children(service, sf["id"])
                    if f.get("mimeType") != FOLDER_MIME
                ]
                if not remote_files:
                    continue

                # Mantém apenas a versão mais recente caso o Drive tenha arquivos duplicados com o mesmo nome
                latest_by_name: dict[str, dict[str, Any]] = {}
                for rf in remote_files:
                    name = Path(rf["name"]).name
                    prev = latest_by_name.get(name)
                    if prev is None or (rf.get("modifiedTime") or "") > (prev.get("modifiedTime") or ""):
                        latest_by_name[name] = rf

                # Verifica se algum arquivo falta ou mudou (tamanho ou MD5)
                missing_or_changed = []
                for name, rf in latest_by_name.items():
                    local_file = target_folder / name
                    remote_size = int(rf.get("size") or 0)
                    remote_md5 = (rf.get("md5Checksum") or "").lower()
                    if not local_file.exists():
                        missing_or_changed.append((rf, local_file))
                    elif remote_size and local_file.stat().st_size != remote_size:
                        missing_or_changed.append((rf, local_file))
                    elif remote_md5 and self._local_md5(local_file) != remote_md5:
                        missing_or_changed.append((rf, local_file))

                if not missing_or_changed:
                    continue

                # Baixa em pasta temporária e move atomicamente se a pasta ainda não existir
                stage_dir = watch_dir / f".staging_{slug}"
                stage_dir.mkdir(parents=True, exist_ok=True)
                for rf, local_file in missing_or_changed:
                    dest = stage_dir / local_file.name if not target_folder.exists() else local_file
                    self._download_file(service, rf["id"], dest)
                    downloaded += 1

                if not target_folder.exists() and stage_dir.exists():
                    stage_dir.replace(target_folder)
                elif stage_dir.exists():
                    for item in stage_dir.iterdir():
                        item.replace(target_folder / item.name)
                    stage_dir.rmdir()

                db.log("gdrive", f"Pacote sincronizado do Google Drive: {slug} ({len(missing_or_changed)} arquivos)")

            return {"folders_checked": len(subfolders), "files_downloaded": downloaded}
        except Exception as exc:
            db.log("gdrive", f"Erro ao sincronizar Google Drive: {exc}", level="ERROR")
            return {"folders_checked": 0, "files_downloaded": 0}

    def upload_markdown_output(self, local_path: Path, target_folder_id: str | None = None) -> str | None:
        """Envia uma pauta ou relatório .md para uma pasta do Google Drive (atualizando se já existir)."""
        folder_id = target_folder_id or settings.gdrive_pautas_folder_id
        if not (settings.enable_gdrive_sync and folder_id and self.token_path.exists()):
            return None
        try:
            service = self._get_service()
            existing = [
                f
                for f in self._list_children(service, folder_id)
                if f.get("name") == local_path.name
            ]
            media = MediaFileUpload(str(local_path), mimetype="text/markdown", resumable=False)
            if existing:
                file_id = existing[0]["id"]
                service.files().update(fileId=file_id, media_body=media).execute()
                return file_id
            meta = {"name": local_path.name, "parents": [folder_id]}
            created = service.files().create(body=meta, media_body=media, fields="id").execute()
            return created.get("id")
        except Exception as exc:
            db.log("gdrive", f"Erro ao enviar {local_path.name} ao Drive: {exc}", level="WARNING")
            return None


gdrive_sync = GoogleDriveSync()
