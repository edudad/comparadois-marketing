from __future__ import annotations

import base64
import math
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from src.analytics.reporter import generate_daily_report
from src.config import settings
from src.dashboard.auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    build_totp_qr_data_uri,
    create_session_token,
    disable_2fa,
    enable_2fa,
    get_or_create_pending_totp_secret,
    is_2fa_enabled,
    is_auth_enabled,
    verify_login,
    verify_session_token,
)
from src.database import db
from src.intelligence.director import generate_editorial_briefs
from src.publishers.dispatcher import dispatch_publication
from src.publishers.tiktok import TikTokPublisher
from src.scheduler.calendar import build_weekly_calendar_view, rebalance_schedule
from src.scheduler.engine import agency_scheduler
from src.watcher.gdrive_sync import gdrive_sync
from src.watcher.scanner import scan_watch_directory

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    agency_scheduler.start()
    yield
    agency_scheduler.stop()


app = FastAPI(
    title=f"{settings.agency_name} — Painel Autônomo",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    """Protege o painel com sessão de login (com 2FA opcional) e Basic Auth para chamadas de API."""
    path = request.url.path
    if not is_auth_enabled() or path.startswith("/media-bridge/") or path in ("/login", "/logout"):
        return await call_next(request)

    # 1. Cookie de sessão assinado (navegador)
    if verify_session_token(request.cookies.get(SESSION_COOKIE_NAME)):
        return await call_next(request)

    # 2. HTTP Basic Auth (apenas para /api/* quando 2FA não está ativo)
    if path.startswith("/api/") and not is_2fa_enabled():
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Basic "):
            try:
                decoded = base64.b64decode(auth[6:]).decode("utf-8")
                user, pwd = decoded.split(":", 1)
                if secrets.compare_digest(user, settings.dashboard_username) and secrets.compare_digest(
                    pwd, settings.dashboard_password
                ):
                    return await call_next(request)
            except Exception:
                pass
        return JSONResponse(status_code=401, content={"detail": "Autenticação necessária"})

    if path.startswith("/api/"):
        return JSONResponse(status_code=401, content={"detail": "Sessão expirada ou inválida"})

    return RedirectResponse(url="/login", status_code=303)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if not is_auth_enabled() or verify_session_token(request.cookies.get(SESSION_COOKIE_NAME)):
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "error": "",
            "username": settings.dashboard_username,
            "totp_enabled": is_2fa_enabled(),
        },
    )


@app.post("/login", response_class=HTMLResponse)
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    totp_code: str = Form(""),
):
    ok, error = verify_login(username, password, totp_code)
    if not ok:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            status_code=401,
            context={
                "error": error,
                "username": username,
                "totp_enabled": is_2fa_enabled(),
            },
        )
    token = create_session_token(settings.dashboard_username)
    resp = RedirectResponse(url="/", status_code=303)
    resp.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
    )
    return resp


@app.get("/logout")
def logout():
    resp = RedirectResponse(url="/login", status_code=303)
    resp.delete_cookie(SESSION_COOKIE_NAME)
    return resp


@app.get("/auth/tiktok/start")
def tiktok_oauth_start():
    """Redireciona para a tela oficial de autorização OAuth 2.0 do TikTok."""
    scopes = "user.info.basic,video.upload"
    if settings.tiktok_post_mode.lower() == "direct":
        scopes = "user.info.basic,video.upload,video.publish"
    url = TikTokPublisher().build_auth_url(scopes=scopes)
    return RedirectResponse(url=url, status_code=302)


@app.get("/security/2fa", response_class=HTMLResponse)
def security_2fa_page(request: Request, message: str = "", error: str = ""):
    totp_on = is_2fa_enabled()
    pending_secret = "" if totp_on else get_or_create_pending_totp_secret()
    qr_uri = "" if totp_on else build_totp_qr_data_uri(pending_secret)
    return templates.TemplateResponse(
        request=request,
        name="security_2fa.html",
        context={
            "agency_name": settings.agency_name,
            "username": settings.dashboard_username,
            "totp_enabled": totp_on,
            "pending_secret": pending_secret,
            "qr_data_uri": qr_uri,
            "message": message,
            "error": error,
        },
    )


@app.post("/security/2fa/enable", response_class=HTMLResponse)
def security_2fa_enable(request: Request, totp_code: str = Form(...)):
    if enable_2fa(totp_code):
        return RedirectResponse(url="/security/2fa?message=2FA+ativado+com+sucesso!", status_code=303)
    return security_2fa_page(request, error="Código 2FA inválido. Confira o horário do celular e tente novamente.")


@app.post("/security/2fa/disable", response_class=HTMLResponse)
def security_2fa_disable(
    request: Request,
    password: str = Form(...),
    totp_code: str = Form(...),
):
    if disable_2fa(password, totp_code):
        return RedirectResponse(url="/security/2fa?message=2FA+desativado.", status_code=303)
    return security_2fa_page(request, error="Senha ou código 2FA incorreto.")


@app.get("/", response_class=HTMLResponse)
def dashboard_home(
    request: Request,
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=5, ge=1, le=100),
):
    all_packages = db.list_packages()
    total_packages = len(all_packages)
    total_pages = max(1, math.ceil(total_packages / per_page))
    current_page = min(page, total_pages)
    start_idx = (current_page - 1) * per_page
    paged_packages = all_packages[start_idx : start_idx + per_page]

    slug_to_page = {
        pkg["slug"]: (idx // per_page) + 1
        for idx, pkg in enumerate(all_packages)
    }
    weekly_calendar = build_weekly_calendar_view(days=7)
    for day in weekly_calendar:
        for entry in day["entries"]:
            entry["target_page"] = slug_to_page.get(entry["slug"], 1)

    for pkg in paged_packages:
        slug_q = quote(pkg["slug"])
        v_hash = quote(pkg.get("content_hash") or "")
        pkg["video_url"] = (
            f"/media-bridge/{slug_q}/{quote(Path(pkg['video_path']).name)}?v={v_hash}"
            if pkg.get("video_path")
            else None
        )
        pkg["image_url"] = (
            f"/media-bridge/{slug_q}/{quote(Path(pkg['image_path']).name)}?v={v_hash}"
            if pkg.get("image_path")
            else None
        )

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "agency_name": settings.agency_name,
            "site_url": settings.site_url,
            "watch_dir": settings.content_watch_dir,
            "dry_run": settings.dry_run,
            "stats": db.get_summary_stats(),
            "credentials": settings.platform_credentials_status(),
            "packages": paged_packages,
            "pagination": {
                "page": current_page,
                "per_page": per_page,
                "total_items": total_packages,
                "total_pages": total_pages,
                "has_prev": current_page > 1,
                "has_next": current_page < total_pages,
                "per_page_options": [3, 5, 10, 20, 50],
            },
            "weekly_calendar": weekly_calendar,
            "briefs": db.list_editorial_briefs(limit=12),
            "trends": db.get_latest_trends(limit=15),
            "logs": db.get_recent_logs(limit=20),
            "jobs": agency_scheduler.list_jobs(),
        },
    )


@app.get("/api/status")
def api_status() -> dict[str, Any]:
    return {
        "agency_name": settings.agency_name,
        "site_url": settings.site_url,
        "dry_run": settings.dry_run,
        "watch_dir": settings.content_watch_dir,
        "stats": db.get_summary_stats(),
        "credentials": settings.platform_credentials_status(),
        "jobs": agency_scheduler.list_jobs(),
    }


@app.post("/api/scan")
def api_scan() -> dict[str, Any]:
    gd = gdrive_sync.sync_incoming_packages() if settings.enable_gdrive_sync else {}
    res = scan_watch_directory()
    res["gdrive"] = gd
    return res


@app.post("/api/schedule/rebalance")
def api_rebalance() -> dict[str, Any]:
    return rebalance_schedule()


@app.post("/api/trends/run")
def api_run_trends() -> dict[str, Any]:
    res = generate_editorial_briefs(top_n=10, refresh_radar=True)
    return {"briefs_count": res["briefs_count"], "file_path": res["file_path"]}


@app.post("/api/report/run")
def api_run_report() -> dict[str, Any]:
    path = generate_daily_report()
    return {"report_path": str(path)}


@app.post("/api/publications/{pub_id}/publish")
def api_publish_one(pub_id: int, dry_run: bool | None = Query(default=None)) -> JSONResponse:
    res = dispatch_publication(pub_id, force_dry_run=dry_run)
    status_code = 200 if res.success else 400
    return JSONResponse(
        status_code=status_code,
        content={
            "success": res.success,
            "platform": res.platform,
            "external_id": res.external_id,
            "external_url": res.external_url,
            "is_dry_run": res.is_dry_run,
            "error": res.error,
        },
    )


@app.api_route("/media-bridge/{slug}/ig-jpeg/{filename}.jpg", methods=["GET", "HEAD"])
def media_bridge_ig_jpeg(slug: str, filename: str):
    """Converte PNG/WEBP para JPEG em memória para compatibilidade 100% com a API do Instagram."""
    import io
    from PIL import Image

    safe_slug = Path(slug).name
    safe_file = Path(filename).name
    target = (settings.watch_path / safe_slug / safe_file).resolve()
    watch_root = settings.watch_path.resolve()

    if not str(target).startswith(str(watch_root)) or not target.is_file():
        raise HTTPException(status_code=404, detail="Imagem não encontrada.")

    with Image.open(target) as img:
        rgb = img.convert("RGB")
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=92, optimize=True)
        jpeg_bytes = buf.getvalue()

    return Response(
        content=jpeg_bytes,
        media_type="image/jpeg",
        headers={
            "Content-Length": str(len(jpeg_bytes)),
            "Cache-Control": "no-cache",
        },
    )


@app.api_route("/media-bridge/{slug}/{filename}", methods=["GET", "HEAD"])
def media_bridge(slug: str, filename: str):
    """Serve arquivos da pasta prontos_para_publicar para preview e APIs."""
    safe_slug = Path(slug).name
    safe_file = Path(filename).name
    target = (settings.watch_path / safe_slug / safe_file).resolve()
    watch_root = settings.watch_path.resolve()

    if not str(target).startswith(str(watch_root)) or not target.is_file():
        raise HTTPException(status_code=404, detail="Arquivo de mídia não encontrado.")
    return FileResponse(path=target, headers={"Cache-Control": "no-cache"})
