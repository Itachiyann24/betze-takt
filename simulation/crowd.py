"""Modèle de foule après le coup de sifflet, minute par minute, pour les 10 arrêts.

Sans dépendance (pas de numpy) : utilisé par db/seed.py (données de référence)
et par simulation/fake_counts.py (démo en direct).

    python -m simulation.crowd          # affiche les chiffres clés SANS / AVEC Betze-Takt

⚠️ HYPOTHÈSES de démonstration, pas des mesures. Ordres de grandeur :
- Fritz-Walter-Stadion : ~49 300 places, ~46 000 spectateurs (moyenne 2. Bundesliga, hypothèse)
- ~11 000 rentrent en bus / shuttle (hypothèse), les autres à pied, en voiture ou en train direct
- shuttles SWK toutes les 3 à 10 min, dernier départ 1 h 30 après le match (swk-kl.de)
"""
from __future__ import annotations

import math
import random

from backend.scheduler import STOPS

# ---------------------------------------------------------------- HYPOTHÈSES
ATTENDANCE = 46_000
BUS_FANS = 11_000          # fans qui rentrent en bus ou shuttle
MINUTES = 150              # on simule 2 h 30 après le coup de sifflet
LEAVE_MEAN = 6             # minutes : délai moyen pour quitter sa place (sans Betze-Takt)
LATE_SHARE = 0.12          # part qui reste un peu (buvette, toilettes) : départ 15 à 40 min
CONGESTION = 1.3           # au pic, les bus mettent jusqu'à 1 + 1.3 = 2,3 x plus de temps (bouchons)
PEAK_FLOW = 0.45           # part des fans en bus qui partent en 15 min et sature la Kantstraße

# Betze-Takt
SHARE_WALK = 0.10          # descendent à pied (gare, centre)
SHARE_STAY = 0.30          # Bleib-Bonus : départ 30 à 45 min après le match
SHARE_PRIORITY = 0.08      # train ou mobilité réduite : servis en premier, ne changent pas leur départ
SHARE_FLEXIBLE = 0.25      # fans « Egal » que Betze-Takt envoie vers l'arrêt le moins chargé
# ---------------------------------------------------------------------------


def _leave_curve(with_betze: bool) -> list[float]:
    """Part des fans en bus qui quittent leur place à chaque minute (somme = part qui prend le bus)."""
    curve = [0.0] * MINUTES
    normal = 1.0 - LATE_SHARE
    late = LATE_SHARE
    stay = 0.0
    if with_betze:
        normal = (1.0 - SHARE_WALK - SHARE_STAY) * (1.0 - LATE_SHARE)
        late = (1.0 - SHARE_WALK - SHARE_STAY) * LATE_SHARE
        stay = SHARE_STAY
    for t in range(MINUTES):
        curve[t] += normal * (math.exp(-t / LEAVE_MEAN) - math.exp(-(t + 1) / LEAVE_MEAN))
        if 15 <= t < 40:
            curve[t] += late / 25
        if 30 <= t < 45:
            curve[t] += stay / 15
    return curve


def _walk_spread(walk: int) -> list[tuple[int, float]]:
    """Temps de marche jusqu'à l'arrêt : walk ± 40 %, réparti uniformément."""
    lo, hi = max(1, round(walk * 0.6)), max(2, round(walk * 1.4))
    n = hi - lo + 1
    return [(d, 1.0 / n) for d in range(lo, hi + 1)]


def simulate(with_betze: bool, bus_fans: int = BUS_FANS, seed: int | None = 7, bus_lane: bool = False) -> dict:
    """bus_lane = voie réservée aux navettes : les bus ne restent plus dans les bouchons.
    Renvoie {"minutes": [...], "stops": {id: {"waiting": [...], "boardings": [...]}}, "summary": {...}}."""
    rng = random.Random(seed)
    leave = _leave_curve(with_betze)
    # flux total qui quitte le stade (sert à estimer les bouchons)
    flow = [x * bus_fans for x in leave]
    out = {"minutes": list(range(MINUTES)), "stops": {}, "summary": {}}
    total_wait_min = 0.0
    total_people = 0.0
    caps = {sid: s["seats"] / s["headway"] for sid, s in STOPS.items()}
    shares = {sid: s["share"] for sid, s in STOPS.items()}
    if with_betze:   # les fans flexibles sont répartis selon la capacité de chaque arrêt
        shares = {sid: (1 - SHARE_FLEXIBLE) * shares[sid] + SHARE_FLEXIBLE * caps[sid] / sum(caps.values())
                  for sid in STOPS}
    for sid, s in STOPS.items():
        arrivals = [0.0] * MINUTES
        for t, x in enumerate(leave):
            for d, p in _walk_spread(s["walk"]):
                if t + d < MINUTES:
                    arrivals[t + d] += x * p * bus_fans * shares[sid]
        q = 0.0
        waiting, boardings = [], []
        for t in range(MINUTES):
            recent = sum(flow[max(0, t - 15):t + 1])
            load = 0.0 if bus_lane else min(1.0, recent / (PEAK_FLOW * bus_fans))
            cong = 1.0 + (CONGESTION * load if s["kind"] != "Linienbus" or s["via_kant"] else CONGESTION * load * 0.5)
            cap = s["seats"] / s["headway"] / cong
            q += arrivals[t]
            b = min(q, cap)
            q -= b
            noise = 1.0 + rng.uniform(-0.04, 0.04) if seed is not None else 1.0
            waiting.append(max(0, round(q * noise)))
            boardings.append(round(b))
            total_wait_min += q
        total_people += sum(arrivals)
        out["stops"][sid] = {"waiting": waiting, "boardings": boardings}
    totals = [sum(out["stops"][s]["waiting"][t] for s in STOPS) for t in range(MINUTES)]
    peak = max(totals)
    clear = next((t for t in range(totals.index(peak), MINUTES) if totals[t] < 100), MINUTES)
    out["total"] = totals
    out["summary"] = {
        "avg_wait_min": round(total_wait_min / total_people, 1) if total_people else 0,
        "peak_waiting": peak,
        "peak_minute": totals.index(peak),
        "cleared_minute": clear,
        "bus_fans": round(total_people),
    }
    return out


if __name__ == "__main__":
    for label, mode, lane in (("OHNE Betze-Takt", False, False), ("MIT Betze-Takt", True, False),
                              ("MIT + Busspur", True, True)):
        s = simulate(mode, bus_lane=lane)["summary"]
        print(f"{label:16s} Ø Wartezeit {s['avg_wait_min']:5.1f} min · Spitze {s['peak_waiting']:5d} Wartende "
              f"(Minute {s['peak_minute']}) · leer nach {s['cleared_minute']} min · {s['bus_fans']} Fans im Bus")
