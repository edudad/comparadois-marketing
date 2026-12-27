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


def test_long_video_weekly_1x_then_2x_after_4_weeks():
    from collections import defaultdict
    from datetime import datetime
    from src.scheduler.calendar import _week_key, pick_dynamic_slot_for_long_video

    ref_now = datetime(2026, 12, 28, 9, 0, 0)  # Segunda-feira 09:00
    occupied = defaultdict(set)
    picks = [pick_dynamic_slot_for_long_video(occupied=occupied, now=ref_now) for _ in range(9)]
    dts = [datetime.fromisoformat(p) for p in picks]

    # Vídeos 1..4: 1 por semana nas próximas 4 semanas (todas Quarta-feira às 19:00)
    first_4_weeks = [_week_key(dt.date()) for dt in dts[:4]]
    assert len(set(first_4_weeks)) == 4
    assert all(dt.weekday() == 2 and dt.strftime("%H:%M") == "19:00" for dt in dts[:4])

    # Vídeos 5..8: como as próximas 4 semanas já têm 1 vídeo, passa para 2x/semana (Domingo às 19:00)
    next_4_weeks = [_week_key(dt.date()) for dt in dts[4:8]]
    assert set(next_4_weeks) == set(first_4_weeks)
    assert all(dt.weekday() == 6 and dt.strftime("%H:%M") == "19:00" for dt in dts[4:8])

    # Vídeo 9: avança para a 5ª semana (próximo bloco de 4 semanas)
    assert _week_key(dts[8].date()) not in set(first_4_weeks)
    assert dts[8].weekday() == 2


def test_youtube_long_video_package(tmp_path: Path):
    from src.publishers.youtube import YouTubePublisher

    pkg_dir = tmp_path / "analise-completa-galaxy-s26-vs-iphone-17"
    pkg_dir.mkdir()
    (pkg_dir / "video_longo_galaxy_s26_vs_iphone17.mp4").write_bytes(b"fake-mp4")
    (pkg_dir / "thumbnail.png").write_bytes(b"fake-png")
    (pkg_dir / "publicacao_redes.md").write_text(
        """# Pacote de Publicação — Galaxy S26 vs iPhone 17: Análise Completa

- **Tipo:** youtube_long
- **Vídeo:** `video_longo_galaxy_s26_vs_iphone17.mp4` (`1920×1080`, `8m15s`)
- **Thumbnail YouTube (16:9):** `thumbnail.png` (`1280×720`)
- **Link oficial do comparativo:** https://comparadois.com.br/celular/samsung-galaxy-s26-vs-apple-iphone-17

---

## 1. YouTube (Vídeo Longo)
**Título (até 100 caracteres):**
```text
Galaxy S26 vs iPhone 17: Comparativo Completo de Câmera, Bateria e Preço em 2026
```

**Descrição:**
```text
Análise completa lado a lado no ComparaDois!

00:00 Introdução
01:20 Tela e Design
03:10 Câmeras e Bateria
06:00 Veredito Custo-Benefício

🔗 Compare completo: https://comparadois.com.br/celular/samsung-galaxy-s26-vs-apple-iphone-17

#galaxys26 #iphone17 #comparadois #tecnologia
```
""",
        encoding="utf-8",
    )

    pkg = parse_content_folder(pkg_dir)
    assert pkg is not None
    assert pkg["metadata"]["content_type"] == "youtube_long"
    assert pkg["image_path"] is not None and pkg["image_path"].endswith("thumbnail.png")
    yt_meta = pkg["metadata"]["platforms"]["youtube"]
    assert "#shorts" not in yt_meta["title"].lower()
    assert "utm_content=long_video" in yt_meta["utm_url"]

    yt_pub = YouTubePublisher()
    res = yt_pub.publish(
        {
            "format": "long_video",
            "title": yt_meta["title"],
            "caption": yt_meta["caption"],
            "video_path": pkg["video_path"],
            "image_path": pkg["image_path"],
            "metadata": pkg["metadata"],
        },
        dry_run=True,
    )
    assert res.success is True
    assert "youtube.com/watch?v=" in (res.external_url or "")
    assert "#shorts" not in res.raw["title"].lower()
    assert res.raw["thumbnail"] == pkg["image_path"]


def test_article_slug_extraction(tmp_path: Path):
    from src.integrations.site_articles import extract_article_slug

    assert (
        extract_article_slug("https://comparadois.com.br/artigos/melhores-celulares-custo-beneficio")
        == "melhores-celulares-custo-beneficio"
    )
    assert (
        extract_article_slug("https://www.comparadois.com.br/artigos/melhores-air-fryers-custo-beneficio/")
        == "melhores-air-fryers-custo-beneficio"
    )
    assert extract_article_slug("https://comparadois.com.br/celular/iphone-17") is None

    d = tmp_path / "video-artigo-notebooks"
    d.mkdir()
    (d / "video_longo_notebooks.mp4").write_bytes(b"mp4")
    (d / "publicacao_redes.md").write_text(
        "# Pacote — Melhores Notebooks\n- **Tipo:** youtube_long\n"
        "- **Link do artigo:** https://comparadois.com.br/artigos/melhores-notebooks-custo-beneficio\n",
        encoding="utf-8",
    )
    pkg = parse_content_folder(d)
    assert pkg is not None
    assert pkg["metadata"]["article_slug"] == "melhores-notebooks-custo-beneficio"
    assert pkg["metadata"]["content_type"] == "youtube_long"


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


def test_instagram_skips_feed_image(tmp_path: Path, monkeypatch):
    from src.watcher import scanner

    pkg_dir = tmp_path / "produto-a-vs-produto-b"
    pkg_dir.mkdir()
    (pkg_dir / "video.mp4").write_bytes(b"fake-mp4")
    (pkg_dir / "capa.png").write_bytes(b"fake-png")

    isolated_db = Database(tmp_path / "agency.db")
    monkeypatch.setattr(scanner, "db", isolated_db)
    monkeypatch.setattr("src.scheduler.calendar.db", isolated_db)

    res = scanner.scan_watch_directory(tmp_path)
    assert res["new_packages"] == 1
    pkgs = isolated_db.list_packages()
    ig_formats = {p["format"] for p in pkgs[0]["publications"] if p["platform"] == "instagram"}
    fb_formats = {p["format"] for p in pkgs[0]["publications"] if p["platform"] == "facebook"}
    assert ig_formats == {"reels"}
    assert fb_formats == {"reels", "feed_image"}
