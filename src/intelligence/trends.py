from __future__ import annotations

import re
import unicodedata
from typing import Any
from urllib.parse import quote

import feedparser
import httpx

from src.config import settings
from src.database import db

IGNORED_SITEMAP_SLUGS = {
    "sobre", "privacidade", "termos", "contato", "admin", "api", "buscar", "busca", "login",
}

# Fallback com todas as 50 categorias reais do comparadois.com.br
DEFAULT_SITE_CATEGORIES = [
    "air-fryer", "ar-condicionado", "aspirador-de-po", "batedeira", "bicicleta",
    "bicicleta-eletrica", "cadeira-gamer", "cafeteira", "caixa-de-som",
    "camera-de-seguranca", "carro", "celular", "climatizador", "colchao",
    "cooktop", "e-reader", "fechadura-digital", "fogao", "fone-de-ouvido",
    "forno-eletrico", "geladeira", "impressora", "lava-loucas",
    "lavadora-de-alta-pressao", "liquidificador", "maquina-de-lavar",
    "micro-ondas", "monitor", "mouse", "notebook", "parafusadeira",
    "patinete-eletrico", "placa-de-video", "pneu", "power-bank", "processador",
    "projetor", "purificador-de-agua", "robo-aspirador", "roteador",
    "secador-de-cabelo", "smart-speaker", "smartwatch", "soundbar", "ssd",
    "tablet", "teclado", "tv", "ventilador", "videogame",
]

# Rótulos amigáveis para consultas de busca em português do Brasil
CATEGORY_SEARCH_TERMS: dict[str, str] = {
    "air-fryer": "air fryer",
    "ar-condicionado": "ar condicionado inverter",
    "aspirador-de-po": "aspirador de po vertical",
    "batedeira": "batedeira planetaria",
    "bicicleta": "bicicleta aro 29",
    "bicicleta-eletrica": "bicicleta eletrica",
    "cadeira-gamer": "cadeira gamer",
    "cafeteira": "cafeteira expresso",
    "caixa-de-som": "caixa de som bluetooth",
    "camera-de-seguranca": "camera de seguranca wifi",
    "carro": "carro 0km",
    "celular": "celular",
    "climatizador": "climatizador de ar",
    "colchao": "colchao casal",
    "cooktop": "cooktop inducao",
    "e-reader": "kindle e-reader",
    "fechadura-digital": "fechadura digital",
    "fogao": "fogao 4 bocas",
    "fone-de-ouvido": "fone bluetooth",
    "forno-eletrico": "forno eletrico",
    "geladeira": "geladeira frost free",
    "impressora": "impressora tanque de tinta",
    "lava-loucas": "lava loucas",
    "lavadora-de-alta-pressao": "lavadora de alta pressao",
    "liquidificador": "liquidificador",
    "maquina-de-lavar": "maquina de lavar",
    "micro-ondas": "microondas",
    "monitor": "monitor gamer",
    "mouse": "mouse gamer",
    "notebook": "notebook",
    "parafusadeira": "parafusadeira",
    "patinete-eletrico": "patinete eletrico",
    "placa-de-video": "placa de video",
    "pneu": "pneu aro 15",
    "power-bank": "power bank",
    "processador": "processador ryzen vs intel",
    "projetor": "projetor",
    "purificador-de-agua": "purificador de agua",
    "robo-aspirador": "robo aspirador",
    "roteador": "roteador wifi 6",
    "secador-de-cabelo": "secador de cabelo",
    "smart-speaker": "alexa echo dot",
    "smartwatch": "smartwatch",
    "soundbar": "soundbar",
    "ssd": "ssd nvme",
    "tablet": "tablet",
    "teclado": "teclado mecanico",
    "tv": "smart tv 4k",
    "ventilador": "ventilador silencioso",
    "videogame": "ps5 vs xbox",
}

# Sementes de comparação direta populares em múltiplas categorias
MULTI_CATEGORY_VS_SEEDS: list[tuple[str, str]] = [
    ("celular", "iphone 17 vs "),
    ("celular", "galaxy s26 vs "),
    ("air-fryer", "air fryer mondial vs "),
    ("ar-condicionado", "ar condicionado lg vs "),
    ("robo-aspirador", "robo aspirador wap vs "),
    ("geladeira", "geladeira brastemp vs "),
    ("maquina-de-lavar", "lava e seca samsung vs "),
    ("tv", "tv lg oled vs "),
    ("notebook", "notebook lenovo vs "),
    ("placa-de-video", "rtx 5060 vs "),
    ("videogame", "ps5 slim vs "),
    ("carro", "byd dolphin vs "),
    ("cafeteira", "nespresso vs "),
    ("fechadura-digital", "fechadura digital intelbras vs "),
    ("cadeira-gamer", "cadeira gamer elements vs "),
    ("smartwatch", "apple watch vs "),
]


def discover_site_categories() -> list[str]:
    """Lê dinamicamente todas as categorias reais do sitemap de comparadois.com.br."""
    sitemap_url = f"{settings.site_url.rstrip('/')}/sitemap.xml"
    try:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            res = client.get(sitemap_url)
            if res.status_code == 200:
                locs = re.findall(r"<loc>https?://[^/]+/([^/<]+)", res.text)
                cats = sorted({slug.strip().lower() for slug in locs if slug and slug.lower() not in IGNORED_SITEMAP_SLUGS})
                if len(cats) >= 10:
                    return cats
    except Exception:
        pass
    return list(DEFAULT_SITE_CATEGORIES)


def _select_rotating_categories(all_categories: list[str], batch_size: int = 16) -> list[str]:
    """Rotaciona entre todas as 50+ categorias a cada rodada do radar para cobrir o site inteiro."""
    if len(all_categories) <= batch_size:
        return all_categories
    cursor_str = db.get_setting("radar_category_cursor", "0")
    try:
        cursor = int(cursor_str) % len(all_categories)
    except ValueError:
        cursor = 0

    selected = [all_categories[(cursor + i) % len(all_categories)] for i in range(batch_size)]
    next_cursor = (cursor + batch_size) % len(all_categories)
    db.set_setting("radar_category_cursor", str(next_cursor))
    return selected


def _infer_category(text: str, all_categories: list[str] | None = None) -> str:
    low = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode("ascii")
    cats = all_categories or DEFAULT_SITE_CATEGORIES
    for cat in cats:
        term = CATEGORY_SEARCH_TERMS.get(cat, cat.replace("-", " "))
        cat_clean = cat.replace("-", " ")
        if cat_clean in low or term in low:
            return cat
    if any(w in low for w in ("iphone", "galaxy", "xiaomi", "redmi", "poco", "motorola", "smartphone")):
        return "celular"
    if any(w in low for w in ("rtx", "rx ", "geforce", "radeon")):
        return "placa-de-video"
    if any(w in low for w in ("ps5", "xbox", "nintendo", "switch")):
        return "videogame"
    if any(w in low for w in ("byd", "hb20", "onix", "corolla", "suv", "hatch")):
        return "carro"
    return "celular"


def classify_intent(query: str) -> tuple[str, float]:
    """Classifica intenção de busca e retorna (intent, score_base)."""
    q = query.lower()
    score = 55.0
    intent = "discovery"

    if re.search(r"\b(vs|versus|ou|comparar|comparativo|diferen[çc]a)\b", q):
        intent = "comparison"
        score = 92.0
    elif re.search(r"\b(melhor|qual comprar|vale a pena|custo.?benef[ií]cio|bom e barato|qual escolher)\b", q):
        intent = "purchase_intent"
        score = 86.0
    elif re.search(r"\b(pre[çc]o|ficha t[ée]cnica|review|an[áa]lise|consumo|silencioso|pot[êe]ncia)\b", q):
        intent = "review"
        score = 76.0

    return intent, score


def fetch_google_autocomplete_multicategory(categories: list[str]) -> list[dict[str, Any]]:
    """Coleta buscas reais em português (BR) distribuídas entre diversas categorias do site."""
    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    # Monta sementes balanceadas: 1 semente de compra + 1 de comparação por categoria selecionada
    seed_pairs: list[tuple[str, str]] = []
    vs_by_cat = {cat: seed for cat, seed in MULTI_CATEGORY_VS_SEEDS}

    for cat in categories:
        term = CATEGORY_SEARCH_TERMS.get(cat, cat.replace("-", " "))
        seed_pairs.append((cat, f"melhor {term} custo beneficio "))
        if cat in vs_by_cat:
            seed_pairs.append((cat, vs_by_cat[cat]))
        else:
            seed_pairs.append((cat, f"{term} qual comprar "))

    with httpx.Client(
        timeout=8.0,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
    ) as client:
        for cat, seed in seed_pairs:
            try:
                url = (
                    "https://suggestqueries.google.com/complete/search"
                    f"?client=firefox&hl=pt-BR&gl=BR&q={quote(seed)}"
                )
                res = client.get(url)
                if res.status_code != 200:
                    continue
                payload = res.json()
                suggestions = payload[1] if isinstance(payload, list) and len(payload) > 1 else []
                for idx, suggestion in enumerate(suggestions[:4]):
                    kw = str(suggestion).strip()
                    key = kw.lower()
                    if not kw or key in seen or key == seed.strip().lower():
                        continue
                    seen.add(key)
                    intent, base_score = classify_intent(kw)
                    position_bonus = max(0.0, (4 - idx) * 1.5)
                    results.append(
                        {
                            "source": "google_autocomplete_br",
                            "keyword": kw,
                            "category": cat,
                            "score": round(min(100.0, base_score + position_bonus), 1),
                            "intent": intent,
                            "related_queries": [seed.strip()],
                            "raw_url": f"https://www.google.com.br/search?q={quote(kw)}",
                        }
                    )
            except Exception:
                continue
    return results


def fetch_google_trends_rss_br(all_categories: list[str]) -> list[dict[str, Any]]:
    """Coleta tendências diárias do Google Trends Brasil que cruzem com qualquer categoria do site."""
    results: list[dict[str, Any]] = []
    match_terms = [
        CATEGORY_SEARCH_TERMS.get(c, c.replace("-", " ")).split()[0]
        for c in all_categories
    ] + ["iphone", "samsung", "galaxy", "xiaomi", "byd", "ps5", "xbox", "kindle", "alexa"]
    match_set = {t.lower() for t in match_terms if len(t) >= 3}

    try:
        feed = feedparser.parse("https://trends.google.com/trending/rss?geo=BR")
        for entry in feed.entries[:30]:
            title = str(entry.get("title", "")).strip()
            if not title:
                continue
            low = unicodedata.normalize("NFKD", title.lower()).encode("ascii", "ignore").decode("ascii")
            if not any(t in low for t in match_set):
                continue
            intent, base_score = classify_intent(title)
            results.append(
                {
                    "source": "google_trends_br",
                    "keyword": title,
                    "category": _infer_category(title, all_categories),
                    "score": round(min(100.0, base_score + 10.0), 1),
                    "intent": intent,
                    "related_queries": [],
                    "raw_url": entry.get("link"),
                }
            )
    except Exception:
        pass
    return results


def fetch_consumer_news_br(all_categories: list[str]) -> list[dict[str, Any]]:
    """Coleta notícias de lançamentos e comparativos no Brasil em múltiplas categorias."""
    results: list[dict[str, Any]] = []
    query = quote(
        '("air fryer" OR "ar condicionado" OR "robô aspirador" OR "geladeira" OR '
        '"notebook" OR "smart tv" OR "placa de vídeo" OR "carro elétrico" OR "celular") '
        '(comparativo OR "vale a pena" OR melhor OR lançamento) when:7d'
    )
    rss_url = f"https://news.google.com/rss/search?q={query}&hl=pt-BR&gl=BR&ceid=BR:pt-419"
    try:
        feed = feedparser.parse(rss_url)
        for entry in feed.entries[:15]:
            raw_title = str(entry.get("title", "")).strip()
            clean_title = re.sub(r"\s+-\s+[^-]+$", "", raw_title).strip()
            if not clean_title:
                continue
            intent, base_score = classify_intent(clean_title)
            results.append(
                {
                    "source": "google_news_br",
                    "keyword": clean_title,
                    "category": _infer_category(clean_title, all_categories),
                    "score": round(min(100.0, base_score), 1),
                    "intent": intent,
                    "related_queries": [],
                    "raw_url": entry.get("link"),
                }
            )
    except Exception:
        pass
    return results


def slugify(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    norm = re.sub(r"[^a-zA-Z0-9]+", "-", norm.lower()).strip("-")
    return norm[:70] or "pauta"


def run_trend_radar() -> list[dict[str, Any]]:
    """Executa o radar multi-categoria em todas as 50+ categorias do ComparaDois."""
    all_categories = discover_site_categories()
    batch_categories = _select_rotating_categories(all_categories, batch_size=16)

    collected: list[dict[str, Any]] = []
    collected.extend(fetch_google_autocomplete_multicategory(batch_categories))
    collected.extend(fetch_google_trends_rss_br(all_categories))
    collected.extend(fetch_consumer_news_br(all_categories))

    best_by_kw: dict[str, dict[str, Any]] = {}
    for item in collected:
        k = item["keyword"].lower().strip()
        if k not in best_by_kw or item["score"] > best_by_kw[k]["score"]:
            best_by_kw[k] = item

    ordered = sorted(best_by_kw.values(), key=lambda x: x["score"], reverse=True)
    if ordered:
        db.save_trends(ordered)
        cats_found = sorted({x["category"] for x in ordered})
        db.log(
            "intelligence",
            f"Radar multi-categoria coletou {len(ordered)} buscas em {len(cats_found)} categorias (de {len(all_categories)} no site).",
            details={"categories": cats_found[:15]},
        )
    else:
        db.log("intelligence", "Radar de tendências executado sem novos itens.", level="WARNING")
    return ordered
