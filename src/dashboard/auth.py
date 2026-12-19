from __future__ import annotations

import base64
import hashlib
import hmac
import io
import secrets
import time

import pyotp
import qrcode

from src.config import settings
from src.database import db

SESSION_COOKIE_NAME = "agency_session"
SESSION_TTL_SECONDS = 7 * 24 * 3600  # 7 dias


def _get_session_secret() -> str:
    sec = db.get_setting("session_secret")
    if not sec:
        sec = secrets.token_hex(32)
        db.set_setting("session_secret", sec)
    return sec


def is_auth_enabled() -> bool:
    return bool(settings.dashboard_password)


def is_2fa_enabled() -> bool:
    return db.get_setting("totp_enabled", "0") == "1" and bool(db.get_setting("totp_secret"))


def get_or_create_pending_totp_secret() -> str:
    sec = db.get_setting("totp_pending_secret")
    if not sec:
        sec = pyotp.random_base32()
        db.set_setting("totp_pending_secret", sec)
    return sec


def build_totp_qr_data_uri(secret: str) -> str:
    uri = pyotp.TOTP(secret).provisioning_uri(
        name=f"{settings.dashboard_username}@marketing.comparadois.com.br",
        issuer_name="Comparadois Marketing",
    )
    img = qrcode.make(uri)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def verify_totp_code(secret: str, code: str) -> bool:
    cleaned = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(cleaned) != 6:
        return False
    return bool(pyotp.TOTP(secret).verify(cleaned, valid_window=1))


def enable_2fa(code: str) -> bool:
    secret = db.get_setting("totp_pending_secret")
    if not secret or not verify_totp_code(secret, code):
        return False
    db.set_setting("totp_secret", secret)
    db.set_setting("totp_enabled", "1")
    db.set_setting("totp_pending_secret", "")
    db.log("security", "Autenticação em dois fatores (2FA TOTP) ativada com sucesso.")
    return True


def disable_2fa(password: str, code: str = "") -> bool:
    if not secrets.compare_digest(password or "", settings.dashboard_password):
        return False
    active_secret = db.get_setting("totp_secret")
    if active_secret and code and not verify_totp_code(active_secret, code):
        return False
    db.set_setting("totp_enabled", "0")
    db.set_setting("totp_secret", "")
    db.set_setting("totp_pending_secret", "")
    db.log("security", "Autenticação em dois fatores (2FA) desativada.")
    return True


def verify_login(username: str, password: str, totp_code: str = "") -> tuple[bool, str]:
    user_ok = secrets.compare_digest((username or "").strip(), settings.dashboard_username)
    pass_ok = secrets.compare_digest(password or "", settings.dashboard_password)
    if not (user_ok and pass_ok):
        return False, "Usuário ou senha inválidos."

    if is_2fa_enabled():
        secret = db.get_setting("totp_secret")
        if not (totp_code or "").strip():
            return False, "Informe o código 2FA do seu aplicativo autenticador."
        if not verify_totp_code(secret, totp_code):
            return False, "Código 2FA inválido ou expirado."

    return True, ""


def create_session_token(username: str) -> str:
    exp = int(time.time()) + SESSION_TTL_SECONDS
    payload = f"{username}:{exp}"
    sig = hmac.new(
        _get_session_secret().encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload}:{sig}"


def verify_session_token(token: str | None) -> bool:
    if not token:
        return False
    try:
        username, exp_str, sig = token.rsplit(":", 2)
        if int(exp_str) < int(time.time()):
            return False
        payload = f"{username}:{exp_str}"
        expected = hmac.new(
            _get_session_secret().encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return secrets.compare_digest(sig, expected) and secrets.compare_digest(
            username, settings.dashboard_username
        )
    except Exception:
        return False
