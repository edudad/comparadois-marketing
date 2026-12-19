from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from src.config import settings
from src.database import db
from src.intelligence.trends import run_trend_radar, slugify


def _build_heuristic_brief(trend: dict[str, Any]) -> dict[str, Any]:
    """Gera pauta estruturada de alta conversão para qualquer categoria do ComparaDois."""
    kw = trend["keyword"]
    cat = trend.get("category", "celular")
    cat_label = cat.replace("-", " ").title()
    intent = trend.get("intent", "discovery")
    slug = slugify(kw)

    if intent == "comparison":
        topic_type = f"Comparativo Direto · {cat_label}"
        hook = f"{kw.title()}: qual entrega mais pelo seu dinheiro hoje? 👀"
        angle = (
            f"Abrir com a diferença de preço nos primeiros 3s, mostrar placar de ficha técnica "
            f"de {cat_label} lado a lado e fechar com a nota de custo-benefício + CTA "
            f"para comparar completo em comparadois.com.br/{cat}."
        )
    elif intent == "purchase_intent":
        topic_type = f"Guia de Compra · {cat_label}"
        hook = f"Antes de comprar {kw}, veja esse comparativo real no ComparaDois! ⚡"
        angle = (
            f"Selecionar os 2 modelos de {cat_label} mais procurados nessa busca, destacar onde cada um "
            f"vence na ficha técnica e direcionar para comparar preços atualizados em comparadois.com.br/{cat}."
        )
    else:
        topic_type = f"Raio-X · {cat_label}"
        hook = f"Todo mundo pesquisando sobre {kw} — mas será que vale o preço? 🔍"
        angle = (
            f"Mostrar os 4 destaques reais da ficha técnica em {cat_label}, comparar com o principal rival "
            f"e perguntar nos comentários qual a audiência escolheria."
        )

    target_url = f"{settings.site_url.rstrip('/')}/{cat}"
    cat_tag = cat.replace("-", "")
    hashtags = f"#{cat_tag} #{slug.replace('-', '')[:22]} #custobeneficio #comparativo #comparadois #shorts"

    return {
        "slug": slug,
        "title": kw[0].upper() + kw[1:] if kw else "Nova Pauta",
        "category": cat,
        "topic_type": topic_type,
        "target_url": target_url,
        "priority_score": trend.get("score", 70.0),
        "hook": hook,
        "angle": angle,
        "suggested_hashtags": hashtags,
        "source_keywords": [kw] + trend.get("related_queries", []),
    }


def _enrich_briefs_with_gemini(briefs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Se GEMINI_API_KEY estiver configurada, aprimora hooks para todas as categorias com Gemini."""
    if not settings.gemini_api_key or not briefs:
        return briefs
    try:
        from google import genai

        client = genai.Client(api_key=settings.gemini_api_key)
        top_titles = "\n".join(
            f"- {b['title']} [Categoria: {b.get('category', 'geral')} | {b['topic_type']}]"
            for b in briefs[:10]
        )
        prompt = (
            "Você é o Diretor de Conteúdo do site brasileiro ComparaDois (www.comparadois.com.br), "
            "que compara fichas técnicas e custo-benefício em mais de 50 categorias (celulares, eletrodomésticos, "
            "carros, hardware, casa inteligente, TVs, etc.).\n"
            "Para cada tema abaixo, escreva UM gancho viral (hook) de até 14 palavras para os 3 primeiros "
            "segundos de Reels/TikTok/Shorts, em português do Brasil natural, específico para a categoria do produto.\n"
            "Retorne exatamente uma linha por tema, no formato: TEMA | HOOK\n\n"
            f"{top_titles}"
        )
        resp = client.models.generate_content(model=settings.gemini_model, contents=prompt)
        text = resp.text or ""
        hook_map: dict[str, str] = {}
        for line in text.splitlines():
            if "|" in line:
                left, right = line.split("|", 1)
                hook_map[left.strip("- ").strip().lower()] = right.strip()

        for b in briefs[:10]:
            key = b["title"].lower()
            for mk, mv in hook_map.items():
                if key in mk or mk in key:
                    b["hook"] = mv
                    break
    except Exception:
        pass
    return briefs


def generate_editorial_briefs(
    top_n: int = 12,
    refresh_radar: bool = True,
    max_per_category: int = 1,
) -> dict[str, Any]:
    """
    Executa o radar multi-categoria e gera pautas diversificadas (1 por categoria na 1ª passada)
    para cobrir todas as 50+ categorias do ComparaDois.
    """
    trends = run_trend_radar() if refresh_radar else db.get_latest_trends(limit=80)
    if not trends:
        return {"briefs_count": 0, "file_path": None}

    existing_slugs = {p["slug"] for p in db.list_packages()}
    briefs: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()
    cat_counts: dict[str, int] = defaultdict(int)

    # 1ª passada: máxima diversidade (no máximo max_per_category pautas por categoria)
    for t in trends:
        b = _build_heuristic_brief(t)
        cat = b["category"]
        if b["slug"] in existing_slugs or b["slug"] in seen_slugs:
            continue
        if cat_counts[cat] >= max_per_category:
            continue
        seen_slugs.add(b["slug"])
        cat_counts[cat] += 1
        briefs.append(b)
        if len(briefs) >= top_n:
            break

    # 2ª passada (caso ainda faltem pautas para atingir top_n): relaxa limite para 2 por categoria
    if len(briefs) < top_n:
        for t in trends:
            b = _build_heuristic_brief(t)
            cat = b["category"]
            if b["slug"] in existing_slugs or b["slug"] in seen_slugs:
                continue
            if cat_counts[cat] >= max_per_category + 1:
                continue
            seen_slugs.add(b["slug"])
            cat_counts[cat] += 1
            briefs.append(b)
            if len(briefs) >= top_n:
                break

    briefs = _enrich_briefs_with_gemini(briefs)

    date_str = datetime.now().strftime("%Y-%m-%d")
    md_path: Path = settings.pautas_dir / f"pautas_{date_str}.md"

    categories_covered = sorted({b["category"] for b in briefs})
    lines = [
        f"# Pautas Recomendadas Multi-Categoria — Agência ComparaDois ({date_str})",
        "",
        f"Baseado em buscas reais no Brasil nas **50+ categorias** de **{settings.site_url}**.",
        f"Categorias nesta rodada ({len(categories_covered)}): `{', '.join(categories_covered)}`.",
        "",
        "---",
        "",
    ]

    for idx, b in enumerate(briefs, start=1):
        b["brief_md_path"] = str(md_path)
        db.upsert_editorial_brief(b)
        lines.extend(
            [
                f"## {idx}. {b['title']} (Score: {b['priority_score']}/100)",
                f"- **Categoria / Formato:** {b['topic_type']}",
                f"- **Hook (3 primeiros segundos):** {b['hook']}",
                f"- **Direcionamento editorial:** {b['angle']}",
                f"- **Categoria no ComparaDois:** {b['target_url']}",
                f"- **Hashtags:** `{b['suggested_hashtags']}`",
                "",
            ]
        )

    md_path.write_text("\n".join(lines), encoding="utf-8")
    try:
        from src.watcher.gdrive_sync import gdrive_sync

        gdrive_sync.upload_markdown_output(md_path)
    except Exception:
        pass
    db.log(
        "director",
        f"Geradas {len(briefs)} pautas diversificadas em {len(categories_covered)} categorias ({md_path.name})",
        details={"file": str(md_path), "categories": categories_covered},
    )
    return {"briefs_count": len(briefs), "file_path": str(md_path), "briefs": briefs}
