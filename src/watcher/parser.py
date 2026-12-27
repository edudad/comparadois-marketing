from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from src.config import settings


VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


def build_utm_url(base_url: str, platform: str, slug: str, fmt: str = "reels") -> str:
    """Adiciona parâmetros UTM para rastrear tráfego enviado ao comparadois.com.br."""
    url = (base_url or settings.site_url).strip()
    if not url.startswith("http"):
        url = f"https://{url}"
    parsed = urlparse(url)
    params = dict(parse_qsl(parsed.query))
    params.update(
        {
            "utm_source": platform,
            "utm_medium": "social",
            "utm_campaign": slug,
            "utm_content": fmt,
        }
    )
    return urlunparse(parsed._replace(query=urlencode(params)))


def probe_video_metadata(video_path: Path) -> dict[str, Any]:
    """Lê duração e resolução do vídeo usando ffprobe (se disponível)."""
    try:
        cmd = [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(video_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if res.returncode != 0:
            return {}
        data = json.loads(res.stdout)
        duration = float(data.get("format", {}).get("duration", 0.0))
        width, height = None, None
        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video":
                width = stream.get("width")
                height = stream.get("height")
                break
        return {
            "duration_sec": round(duration, 2),
            "width": width,
            "height": height,
        }
    except Exception:
        return {}


def _extract_code_blocks(section_text: str) -> list[str]:
    """Extrai blocos ```text ... ``` ou ``` ... ``` de uma seção Markdown."""
    pattern = re.compile(r"```(?:text|txt)?\s*\n(.*?)\n```", re.DOTALL | re.IGNORECASE)
    return [m.group(1).strip() for m in pattern.finditer(section_text)]


def _extract_hashtags(text: str) -> list[str]:
    return re.findall(r"#([A-Za-zÀ-ÿ0-9_]+)", text)


def _split_markdown_sections(md_text: str) -> dict[str, str]:
    """Divide o markdown em seções por cabeçalho ##."""
    sections: dict[str, str] = {"_header": ""}
    current = "_header"
    for line in md_text.splitlines():
        m = re.match(r"^##\s+(.*)$", line.strip())
        if m:
            current = m.group(1).strip().lower()
            sections[current] = ""
        else:
            sections[current] = sections.get(current, "") + line + "\n"
    return sections


def _generate_facebook_copy(
    title: str,
    instagram_caption: str,
    youtube_desc: str,
    utm_url: str,
) -> str:
    """Cria copy otimizada para Facebook com link clicável + UTM para comparadois.com.br."""
    base = instagram_caption or youtube_desc or title
    # Remove menções exclusivas do Instagram como "(link na bio)" e "#reels"
    cleaned = re.sub(r"\(link na bio\)", "", base, flags=re.IGNORECASE)
    cleaned = re.sub(r"#reels\b", "#facebookreels", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.strip()

    if "comparadois.com.br" in cleaned:
        # Garante link clicável completo com UTM no final
        cleaned = f"{cleaned}\n\n👉 Confira o comparativo completo e preços atualizados:\n{utm_url}"
    else:
        cleaned = f"{cleaned}\n\n🔗 Compare lado a lado no Comparadois:\n{utm_url}"
    return cleaned


def _is_long_video(
    video_file: Path | None,
    video_meta: dict[str, Any],
    md_raw: str = "",
) -> bool:
    """Detecta automaticamente se o pacote é um vídeo longo exclusivo para YouTube (16:9 ou >65s)."""
    if re.search(r"^\s*-\s*\*\*Tipo:\*\*\s*(youtube_long|video_longo|v[ií]deo longo)", md_raw, re.MULTILINE | re.IGNORECASE):
        return True
    if video_file:
        low_name = video_file.name.lower()
        if any(tok in low_name for tok in ("video_longo", "youtube_long", "video_youtube")):
            return True
    width = video_meta.get("width")
    height = video_meta.get("height")
    duration = video_meta.get("duration_sec") or 0.0
    if width and height and width > height:
        return True
    if duration > 65.0:
        return True
    return False


def parse_publication_markdown(md_path: Path, slug: str, is_long: bool = False) -> dict[str, Any]:
    """Faz parsing do arquivo publicacao_redes.md (suporta Shorts multi-redes e Vídeo Longo YouTube)."""
    raw = md_path.read_text(encoding="utf-8", errors="replace")
    sections = _split_markdown_sections(raw)

    # Título principal (# Pacote de Publicação — ...)
    title_match = re.search(r"^#\s+(?:Pacote de Publicação\s*[—–-]\s*)?(.+)$", raw, re.MULTILINE)
    title = title_match.group(1).strip() if title_match else slug.replace("-", " ").title()

    # Link oficial do comparativo/ficha/artigo
    url_match = re.search(r"https?://(?:www\.)?comparadois\.com\.br[^\s\)\]]*", raw)
    official_url = url_match.group(0).rstrip(".,;") if url_match else settings.site_url

    # Link do artigo no site (ex.: https://comparadois.com.br/artigos/<slug>)
    article_match = re.search(
        r"https?://(?:www\.)?comparadois\.com\.br/artigos/([a-zA-Z0-9_-]+)",
        raw,
    )
    article_url = article_match.group(0).rstrip(".,;") if article_match else None
    article_slug = article_match.group(1) if article_match else None

    tiktok_caption = ""
    yt_title = ""
    yt_description = ""
    ig_caption = ""
    fb_caption = ""

    for sec_name, sec_body in sections.items():
        blocks = _extract_code_blocks(sec_body)
        if "tiktok" in sec_name and blocks:
            tiktok_caption = blocks[0]
        elif "youtube" in sec_name:
            if len(blocks) >= 2:
                yt_title = blocks[0]
                yt_description = blocks[1]
            elif len(blocks) == 1:
                yt_description = blocks[0]
        elif "instagram" in sec_name and blocks:
            ig_caption = blocks[0]
        elif "facebook" in sec_name and blocks:
            fb_caption = blocks[0]

    # Fallbacks inteligentes caso alguma seção esteja ausente
    if not yt_title:
        yt_title = title[:100] if is_long else f"{title[:58]} #shorts"
    if not yt_description:
        yt_description = ig_caption or tiktok_caption or f"Confira no Comparadois: {official_url}"
    if not tiktok_caption:
        tiktok_caption = ig_caption or yt_description
    if not ig_caption:
        ig_caption = tiktok_caption or yt_description

    yt_content_tag = "long_video" if is_long else "shorts"
    yt_utm = build_utm_url(official_url, "youtube", slug, yt_content_tag)
    ig_utm = build_utm_url(official_url, "instagram", slug, "reels")
    fb_utm = build_utm_url(official_url, "facebook", slug, "reels")
    tt_utm = build_utm_url(official_url, "tiktok", slug, "video")

    # Injeta UTM na descrição do YouTube substituindo o link cru
    if official_url in yt_description and "utm_source=" not in yt_description:
        yt_description_utm = yt_description.replace(official_url, yt_utm)
    else:
        yt_description_utm = f"{yt_description}\n\n🔗 {yt_utm}"

    if not fb_caption:
        fb_caption = _generate_facebook_copy(title, ig_caption, yt_description, fb_utm)

    hashtags = list(
        dict.fromkeys(
            _extract_hashtags(yt_description)
            + _extract_hashtags(ig_caption)
            + _extract_hashtags(tiktok_caption)
        )
    )

    return {
        "title": title,
        "content_type": "youtube_long" if is_long else "short",
        "official_url": official_url,
        "article_url": article_url,
        "article_slug": article_slug,
        "hashtags": hashtags,
        "platforms": {
            "youtube": {
                "title": yt_title[:100],
                "caption": yt_description_utm,
                "utm_url": yt_utm,
                "tags": hashtags[:15],
            },
            "instagram": {
                "title": title,
                "caption": ig_caption,
                "utm_url": ig_utm,
                "tags": hashtags[:20],
            },
            "facebook": {
                "title": title,
                "caption": fb_caption,
                "utm_url": fb_utm,
                "tags": hashtags[:15],
            },
            "tiktok": {
                "title": title[:150],
                "caption": tiktok_caption,
                "utm_url": tt_utm,
                "tags": hashtags[:15],
            },
        },
    }


def parse_content_folder(folder: Path) -> dict[str, Any] | None:
    """Lê uma subpasta em prontos_para_publicar e monta o pacote estruturado."""
    if not folder.is_dir() or folder.name.startswith("."):
        return None

    slug = folder.name
    files = list(folder.iterdir())

    video_file = next(
        (f for f in sorted(files) if f.is_file() and f.suffix.lower() in VIDEO_EXTENSIONS),
        None,
    )
    # Prioriza thumbnail/capa explícita se existir (para vídeo longo), senão pega qualquer imagem
    image_candidates = [f for f in sorted(files) if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS]
    image_file = next(
        (f for f in image_candidates if any(k in f.name.lower() for k in ("thumb", "capa", "youtube"))),
        image_candidates[0] if image_candidates else None,
    )
    md_file = next(
        (f for f in sorted(files) if f.is_file() and f.suffix.lower() == ".md"),
        None,
    )

    # Precisa ter pelo menos vídeo ou imagem
    if not video_file and not image_file:
        return None

    video_meta = probe_video_metadata(video_file) if video_file else {}
    md_raw = md_file.read_text(encoding="utf-8", errors="replace") if md_file else ""
    is_long = _is_long_video(video_file, video_meta, md_raw)

    if md_file:
        parsed = parse_publication_markdown(md_file, slug, is_long=is_long)
    else:
        default_title = slug.replace("-", " ").replace("_", " ").title()
        parsed = {
            "title": default_title,
            "content_type": "youtube_long" if is_long else "short",
            "official_url": settings.site_url,
            "hashtags": ["comparadois", "tecnologia"],
            "platforms": {
                p: {
                    "title": default_title,
                    "caption": f"{default_title}\n\nCompare em {build_utm_url(settings.site_url, p, slug, 'long_video' if is_long else 'reels')}",
                    "utm_url": build_utm_url(settings.site_url, p, slug, "long_video" if is_long else "reels"),
                    "tags": ["comparadois", "tecnologia"],
                }
                for p in ("youtube", "instagram", "facebook", "tiktok")
            },
        }

    # Hash de integridade para detectar alterações futuras no pacote
    hasher = hashlib.sha256()
    for f in sorted([x for x in (video_file, image_file, md_file) if x]):
        stat = f.stat()
        hasher.update(f"{f.name}:{stat.st_size}:{int(stat.st_mtime)}".encode("utf-8"))

    return {
        "slug": slug,
        "title": parsed["title"],
        "folder_path": str(folder),
        "video_path": str(video_file) if video_file else None,
        "image_path": str(image_file) if image_file else None,
        "markdown_path": str(md_file) if md_file else None,
        "official_url": parsed["official_url"],
        "video_duration_sec": video_meta.get("duration_sec"),
        "video_width": video_meta.get("width"),
        "video_height": video_meta.get("height"),
        "metadata": parsed,
        "content_hash": hasher.hexdigest()[:16],
    }
