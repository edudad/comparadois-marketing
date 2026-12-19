from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.database import Database
from src.intelligence.trends import classify_intent, slugify
from src.watcher.parser import build_utm_url, parse_content_folder


def test_utm_builder():
    url = build_utm_url(
        "https://comparadois.com.br/celular/apple-iphone-17-vs-apple-iphone-17-pro-max",
        "instagram",
        "iphone17-vs-iphone17-pro-max",
        "reels",
    )
    assert "utm_source=instagram" in url
    assert "utm_medium=social" in url
    assert "utm_campaign=iphone17-vs-iphone17-pro-max" in url
    assert "utm_content=reels" in url


def test_intent_classifier():
    intent, score = classify_intent("iphone 17 vs galaxy s26 ultra")
    assert intent == "comparison"
    assert score >= 90.0

    intent2, score2 = classify_intent("melhor air fryer custo beneficio 2026")
    assert intent2 == "purchase_intent"
    assert score2 >= 85.0


def test_slugify():
    assert slugify("iPhone 17 vs Galaxy S26 — Custo-Benefício!") == "iphone-17-vs-galaxy-s26-custo-beneficio"


def test_parse_real_content_folder():
    folder = Path(r"D:\Projetos\edicao\prontos_para_publicar\iphone17-vs-iphone17-pro-max")
    if not folder.exists():
        return
    pkg = parse_content_folder(folder)
    assert pkg is not None
    assert pkg["slug"] == "iphone17-vs-iphone17-pro-max"
    assert pkg["video_path"] is not None
    assert pkg["image_path"] is not None
    assert "comparadois.com.br" in pkg["official_url"]
    platforms = pkg["metadata"]["platforms"]
    for name in ("youtube", "instagram", "facebook", "tiktok"):
        assert name in platforms
        assert platforms[name]["caption"]
        assert "utm_source=" + name in platforms[name]["utm_url"]


def test_database_isolated(tmp_path: Path):
    test_db = Database(tmp_path / "test.db")
    pkg_id, is_new = test_db.upsert_package(
        {
            "slug": "teste-celular",
            "title": "Teste Celular",
            "folder_path": str(tmp_path),
            "official_url": "https://www.comparadois.com.br",
            "metadata": {"platforms": {}},
            "content_hash": "abc123",
        }
    )
    assert is_new is True
    assert pkg_id > 0
    pub_id = test_db.ensure_publication(
        package_id=pkg_id,
        platform="youtube",
        fmt="shorts",
        title="Teste #shorts",
        caption="Desc",
        utm_url="https://www.comparadois.com.br?utm_source=youtube",
    )
    assert pub_id > 0
    test_db.update_publication_status(pub_id, "dry_run", external_id="yt_1", is_dry_run=True)
    pub = test_db.get_publication(pub_id)
    assert pub is not None
    assert pub["status"] == "dry_run"


def test_weekly_dynamic_calendar_distribution():
    from collections import defaultdict
    from datetime import datetime
    from src.scheduler.calendar import pick_dynamic_slot_for_package

    ref_now = datetime(2026, 12, 21, 9, 0, 0)  # Segunda-feira 09:00
    occupied = defaultdict(set)
    picks = [pick_dynamic_slot_for_package(occupied=occupied, now=ref_now) for _ in range(10)]

    # Primeiros 7 pacotes devem cair em 7 dias distintos (1 por dia na semana, no horário nobre 18:30)
    first_7_dates = [datetime.fromisoformat(p).date() for p in picks[:7]]
    assert len(set(first_7_dates)) == 7
    assert all(p.endswith("T18:30:00") for p in picks[:7])

    # Pacotes 8, 9 e 10 (>7 na semana) devem entrar no 2º horário (12:00) dos dias da semana
    next_3_times = [datetime.fromisoformat(p).strftime("%H:%M") for p in picks[7:10]]
    assert all(t == "12:00" for t in next_3_times)
    next_3_dates = [datetime.fromisoformat(p).date() for p in picks[7:10]]
    assert len(set(next_3_dates)) == 3


def test_dashboard_api():
    from src.config import settings
    from src.dashboard.app import app

    with TestClient(app) as client:
        auth = (settings.dashboard_username, settings.dashboard_password) if settings.dashboard_password else None
        res = client.get("/api/status", auth=auth)
        assert res.status_code == 200
        body = res.json()
        assert "stats" in body
        assert "credentials" in body
        login_html = client.get("/login")
        assert login_html.status_code in (200, 303)
