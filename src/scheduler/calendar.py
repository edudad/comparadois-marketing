from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.config import settings
from src.database import db

# Ordem de prioridade dos horários ao distribuir pacotes:
# 1º conteúdo do dia vai no horário nobre (ex.: 18:30);
# se houver >7 conteúdos na semana, o 2º vai no almoço (12:00) e o 3º à noite (20:30).
DEFAULT_PRIORITY_SLOTS = ["18:30", "12:00", "20:30"]

# Dias e horário padrão para Vídeos Longos do YouTube (0=Seg .. 6=Dom):
# 1º vídeo da semana: Quarta-feira (2) às 19:00
# 2º vídeo da semana (quando as próximas 4 semanas já têm 1/semana): Domingo (6) às 19:00
LONG_VIDEO_WEEKDAYS = [2, 6]
LONG_VIDEO_HOUR_MIN = "19:00"
LONG_VIDEO_WINDOW_WEEKS = 4


def _get_now() -> datetime:
    try:
        tz = ZoneInfo(settings.timezone)
    except Exception:
        tz = None
    return datetime.now(tz)


def _ordered_priority_slots() -> list[str]:
    """Retorna os slots configurados priorizando o horário nobre (18:30) primeiro."""
    configured = settings.slot_list or DEFAULT_PRIORITY_SLOTS
    # Se 18:30 estiver presente, coloca em primeiro como slot principal do dia
    ordered = []
    if "18:30" in configured:
        ordered.append("18:30")
    for s in configured:
        if s not in ordered:
            ordered.append(s)
    return ordered or DEFAULT_PRIORITY_SLOTS


def _parse_slot_dt(day: date, slot_hhmm: str, tz) -> datetime | None:
    try:
        hh, mm = [int(x) for x in slot_hhmm.split(":")]
        return datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
    except ValueError:
        return None


def get_occupied_package_slots(
    exclude_package_id: int | None = None,
    content_type: str | None = None,
) -> dict[date, set[str]]:
    """Mapa de {data: {slot_HH:MM, ...}} já ocupados por pacotes agendados ou publicados."""
    occupied: dict[date, set[str]] = defaultdict(set)
    for pkg in db.list_packages():
        if exclude_package_id is not None and pkg["id"] == exclude_package_id:
            continue
        pkg_type = pkg.get("metadata", {}).get("content_type", "short")
        if content_type is not None and pkg_type != content_type:
            continue
        for pub in pkg["publications"]:
            if pub["status"] not in ("scheduled", "pending", "published"):
                continue
            ts = pub.get("scheduled_at") or pub.get("published_at")
            if not ts:
                continue
            try:
                dt = datetime.fromisoformat(ts)
                occupied[dt.date()].add(dt.strftime("%H:%M"))
            except ValueError:
                continue
    return occupied


def _week_key(d: date) -> date:
    """Retorna a segunda-feira (início da semana ISO) da data informada."""
    return d - timedelta(days=d.weekday())


def pick_dynamic_slot_for_long_video(
    occupied: dict[date, set[str]] | None = None,
    now: datetime | None = None,
    window_weeks: int = LONG_VIDEO_WINDOW_WEEKS,
) -> str:
    """
    Agenda vídeos longos do YouTube com cadência própria:
    - Fase 1 (1× por semana): preenche primeiro 1 vídeo por semana nas próximas 4 semanas
      (preferencialmente Quarta às 19:00; se já passou nesta semana, usa Domingo às 19:00).
    - Fase 2 (2× por semana): somente quando todas as próximas 4 semanas já tiverem 1 vídeo
      programado, distribui os próximos como 2º vídeo da semana (Quarta + Domingo às 19:00).
    - Quando as 4 semanas atingirem 2×/semana (8 vídeos), avança para o próximo bloco de 4 semanas.
    """
    ref_now = now or _get_now()
    tz = ref_now.tzinfo
    cutoff = ref_now + timedelta(minutes=5)
    occ = occupied if occupied is not None else get_occupied_package_slots(content_type="youtube_long")

    # Conta quantos vídeos longos já existem por semana (chave = segunda-feira da semana)
    def count_in_week(monday: date) -> int:
        total = 0
        for offset in range(7):
            d = monday + timedelta(days=offset)
            total += len(occ.get(d, set()))
        return total

    base_monday = _week_key(ref_now.date())
    # Se todos os slots desta semana já passaram, começa da semana seguinte
    this_week_has_future = any(
        (_parse_slot_dt(base_monday + timedelta(days=wd), LONG_VIDEO_HOUR_MIN, tz) or ref_now) > cutoff
        for wd in LONG_VIDEO_WEEKDAYS
    )
    if not this_week_has_future:
        base_monday = base_monday + timedelta(days=7)

    # Percorre blocos de 4 semanas (até 12 blocos = 48 semanas à frente)
    for block_idx in range(0, 12):
        block_mondays = [
            base_monday + timedelta(weeks=block_idx * window_weeks + w)
            for w in range(window_weeks)
        ]

        # Nível 1: 1 vídeo por semana nas 4 semanas; Nível 2: 2 vídeos por semana nas 4 semanas
        for max_per_week in (1, 2):
            for monday in block_mondays:
                if count_in_week(monday) >= max_per_week:
                    continue
                for wd in LONG_VIDEO_WEEKDAYS:
                    day = monday + timedelta(days=wd)
                    if LONG_VIDEO_HOUR_MIN in occ.get(day, set()):
                        continue
                    candidate = _parse_slot_dt(day, LONG_VIDEO_HOUR_MIN, tz)
                    if candidate and candidate > cutoff:
                        occ.setdefault(day, set()).add(LONG_VIDEO_HOUR_MIN)
                        return candidate.replace(tzinfo=None).isoformat(timespec="seconds")

    fallback = (ref_now + timedelta(days=1)).replace(hour=19, minute=0, second=0, microsecond=0, tzinfo=None)
    return fallback.isoformat(timespec="seconds")


def pick_dynamic_slot_for_package(
    occupied: dict[date, set[str]] | None = None,
    now: datetime | None = None,
    window_days: int = 7,
) -> str:
    """
    Escolhe o melhor horário para um pacote seguindo a regra semanal:
    - Todas as redes do mesmo pacote recebem a MESMA data/horário.
    - Semana a semana (blocos de 7 dias):
      1) Primeiro garante 1 conteúdo por dia em todos os 7 dias da semana (slot principal).
      2) Só quando os 7 dias já tiverem 1 conteúdo (mais de 7 pacotes na semana),
         distribui nos demais horários do dia (2º slot, 3º slot...).
      3) Quando todos os slots da semana estiverem cheios, avança para a próxima semana.
    """
    ref_now = now or _get_now()
    tz = ref_now.tzinfo
    cutoff = ref_now + timedelta(minutes=5)
    occ = occupied if occupied is not None else get_occupied_package_slots()
    slots = _ordered_priority_slots()

    # Percorre semanas consecutivas (até 8 semanas à frente)
    for week_idx in range(0, 8):
        week_start = ref_now.date() + timedelta(days=week_idx * window_days)
        week_days = [week_start + timedelta(days=d) for d in range(window_days)]

        # Para cada nível de densidade na semana (1º post/dia, depois 2º post/dia, depois 3º...)
        for max_per_day in range(1, len(slots) + 1):
            for day in week_days:
                day_slots_used = occ.get(day, set())
                if len(day_slots_used) >= max_per_day:
                    continue
                # Tenta encaixar no primeiro slot prioritário ainda livre e futuro neste dia
                for slot_str in slots:
                    if slot_str in day_slots_used:
                        continue
                    candidate = _parse_slot_dt(day, slot_str, tz)
                    if candidate and candidate > cutoff:
                        occ.setdefault(day, set()).add(slot_str)
                        return candidate.replace(tzinfo=None).isoformat(timespec="seconds")

    # Fallback seguro
    fallback = (ref_now + timedelta(hours=1)).replace(tzinfo=None)
    return fallback.isoformat(timespec="seconds")


def rebalance_schedule(now: datetime | None = None) -> dict[str, Any]:
    """
    Reorganiza dinamicamente todos os pacotes com publicações 'scheduled'/'pending',
    mantendo todas as redes do mesmo pacote na mesma data/horário e distribuindo
    1 por dia na semana (ou múltiplos horários se houver >7 pacotes).
    """
    ref_now = now or _get_now()
    pkgs = db.list_packages()

    # Separa ocupação e fila entre vídeos curtos (diário) e vídeos longos (1x/sem -> 2x/sem)
    occupied_short: dict[date, set[str]] = defaultdict(set)
    occupied_long: dict[date, set[str]] = defaultdict(set)
    pending_short: list[dict[str, Any]] = []
    pending_long: list[dict[str, Any]] = []

    for pkg in sorted(pkgs, key=lambda p: p["discovered_at"]):
        is_long = pkg.get("metadata", {}).get("content_type") == "youtube_long"
        has_schedulable = any(pub["status"] in ("scheduled", "pending") for pub in pkg["publications"])
        if not has_schedulable:
            target_occ = occupied_long if is_long else occupied_short
            for pub in pkg["publications"]:
                if pub["status"] == "published" and pub.get("published_at"):
                    try:
                        dt = datetime.fromisoformat(pub["published_at"])
                        if dt.date() >= _week_key(ref_now.date()):
                            target_occ[dt.date()].add(dt.strftime("%H:%M"))
                    except ValueError:
                        pass
            continue
        if is_long:
            pending_long.append(pkg)
        else:
            pending_short.append(pkg)

    rebalanced_packages = 0
    updated_publications = 0
    assignments: list[dict[str, str]] = []

    with db.connect() as conn:
        for pkg in pending_short:
            chosen_iso = pick_dynamic_slot_for_package(occupied=occupied_short, now=ref_now)
            rebalanced_packages += 1
            assignments.append({"slug": pkg["slug"], "title": pkg["title"], "scheduled_at": chosen_iso})
            for pub in pkg["publications"]:
                if pub["status"] in ("scheduled", "pending"):
                    conn.execute(
                        "UPDATE publications SET status = 'scheduled', scheduled_at = ?, updated_at = ? WHERE id = ?",
                        (chosen_iso, ref_now.replace(tzinfo=None).isoformat(timespec="seconds"), pub["id"]),
                    )
                    updated_publications += 1

        for pkg in pending_long:
            chosen_iso = pick_dynamic_slot_for_long_video(occupied=occupied_long, now=ref_now)
            rebalanced_packages += 1
            assignments.append({"slug": pkg["slug"], "title": pkg["title"], "scheduled_at": chosen_iso})
            for pub in pkg["publications"]:
                if pub["status"] in ("scheduled", "pending"):
                    conn.execute(
                        "UPDATE publications SET status = 'scheduled', scheduled_at = ?, updated_at = ? WHERE id = ?",
                        (chosen_iso, ref_now.replace(tzinfo=None).isoformat(timespec="seconds"), pub["id"]),
                    )
                    updated_publications += 1

    db.log(
        "scheduler",
        f"Cronograma semanal rebalanceado: {rebalanced_packages} pacotes ({updated_publications} publicações).",
        details={"assignments": assignments[:10]},
    )
    return {
        "rebalanced_packages": rebalanced_packages,
        "updated_publications": updated_publications,
        "assignments": assignments,
    }


def build_weekly_calendar_view(days: int = 7) -> list[dict[str, Any]]:
    """Monta a visão de calendário dos próximos N dias para o painel web."""
    ref_now = _get_now()
    weekday_pt = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
    pkgs = db.list_packages()

    # Agrupa pacotes por data (usando a data agendada/publicada)
    by_day: dict[date, list[dict[str, Any]]] = defaultdict(list)
    for pkg in pkgs:
        # Encontra o horário principal do pacote (scheduled primeiro, senão published)
        active_pubs = [p for p in pkg["publications"] if p["status"] in ("scheduled", "pending", "published")]
        if not active_pubs:
            continue
        ts = active_pubs[0].get("scheduled_at") or active_pubs[0].get("published_at")
        if not ts:
            continue
        try:
            dt = datetime.fromisoformat(ts)
        except ValueError:
            continue
        platforms = sorted({p["platform"] for p in active_pubs})
        statuses = {p["status"] for p in active_pubs}
        state = "published" if statuses == {"published"} else "scheduled"
        by_day[dt.date()].append(
            {
                "slug": pkg["slug"],
                "title": pkg["title"],
                "time": dt.strftime("%H:%M"),
                "platforms": platforms,
                "state": state,
            }
        )

    calendar_days: list[dict[str, Any]] = []
    for offset in range(days):
        d = ref_now.date() + timedelta(days=offset)
        items = sorted(by_day.get(d, []), key=lambda x: x["time"])
        calendar_days.append(
            {
                "date_iso": d.isoformat(),
                "date_label": d.strftime("%d/%m"),
                "weekday": weekday_pt[d.weekday()],
                "is_today": offset == 0,
                "entries": items,
            }
        )
    return calendar_days
