"""Logique de Betze-Takt : attribution des créneaux et état des arrêts.

Ce module n'a aucune dépendance externe, pour pouvoir être testé seul :
    python3 -m backend.scheduler

Toutes les valeurs ci-dessous sont des HYPOTHÈSES de démo, à ajuster.
Aucune donnée personnelle n'est stockée : pas de nom, pas de téléphone, pas de position.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

# --- Hypothèses (à afficher sur la diapositive « Nos hypothèses ») ---------
HEADWAY_MIN = 5          # une navette part de chaque arrêt toutes les 5 minutes
SEATS_PER_SHUTTLE = 80   # places par navette
PRIORITY_SHARE = 0.25    # part des places réservées aux prioritaires (train, mobilité réduite)
TRAIN_BUFFER_MIN = 10    # arriver à la gare au moins 10 min avant le train
STAY_DELAY_MIN = 30      # durée du Bleib-Bonus
KANT_DETOUR_MIN = 8      # détour si la Kantstraße est fermée
HORIZON_MIN = 120        # on planifie les départs sur 2 heures
BUSY_WAITING = 250       # au-delà : arrêt « chargé » (orange)
FULL_WAITING = 500       # au-delà : arrêt « débordé » (rouge)
FULL_REPORTS = 5         # ou 5 signalements « Arrêt bondé » en 10 min
REPORT_WINDOW_S = 600    # on garde les signalements 10 minutes

STOPS = {
    "A": {"name": "Haltestelle A → Hauptbahnhof", "dest": "Hbf", "travel": 12, "accessible": True, "via_kant": True},
    "B": {"name": "Haltestelle B → P+R Ost", "dest": "P+R Ost", "travel": 10, "accessible": False, "via_kant": True},
    "C": {"name": "Haltestelle C → Innenstadt", "dest": "Innenstadt", "travel": 9, "accessible": True, "via_kant": False},
}

TEXT = {
    "de": {
        "train_ok": "Dein Shuttle mit Priorität – du erreichst deinen Zug.",
        "train_risk": "Achtung: kein Shuttle erreicht deinen Zug sicher. Nimm den nächsten Platz und plane einen späteren Zug ein.",
        "prio": "Priorität: barrierefreier Shuttle.",
        "now": "Dein Shuttle.",
        "stay": "Bleib-Bonus! Bleib noch 30 Min. im Stadion, dann fast ohne Warten nach Hause.",
        "walk": "Zu Fuß: folge der Beschilderung Richtung Innenstadt. Danke, du machst Platz im Shuttle!",
        "info_only": "Heute nur Information: bitte folge den Durchsagen im Stadion.",
        "full": "Alle Shuttles sind in den nächsten 2 Stunden voll.",
    },
    "en": {
        "train_ok": "Your priority shuttle – you will make your train.",
        "train_risk": "Warning: no shuttle safely reaches your train. Take the next seat and plan a later train.",
        "prio": "Priority: step-free shuttle.",
        "now": "Your shuttle.",
        "stay": "Stay bonus! Stay 30 more minutes in the stadium, then ride home with almost no wait.",
        "walk": "On foot: follow the signs towards the city centre. Thanks for freeing a seat!",
        "info_only": "Information only today: please follow the stadium announcements.",
        "full": "All shuttles are full for the next 2 hours.",
    },
}


def _minute_now() -> int:
    n = datetime.now()
    return n.hour * 60 + n.minute


def _fmt(minute: int) -> str:
    minute %= 24 * 60
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _parse_hhmm(value: str | None) -> int | None:
    """"18:12" -> 1092. Renvoie None si vide ou invalide (ex. "25:99", "abc")."""
    if not value:
        return None
    try:
        h, m = value.strip().split(":")
        h, m = int(h), int(m)
    except ValueError:
        return None
    if not (0 <= h < 24 and 0 <= m < 60):
        return None
    return h * 60 + m


@dataclass
class State:
    kantstrasse_closed: bool = False
    info_only: bool = False
    closed_stops: set[str] = field(default_factory=set)
    waiting: dict[str, int] = field(default_factory=lambda: {s: 0 for s in STOPS})
    boardings: dict[str, int] = field(default_factory=lambda: {s: 0 for s in STOPS})
    reports: list[tuple[float, str]] = field(default_factory=list)   # (horodatage, arrêt)
    # places réservées : (arrêt, minute de départ) -> (places normales, places prioritaires)
    booked: dict[tuple[str, int], list[int]] = field(default_factory=dict)
    stats: dict[str, int] = field(default_factory=lambda: {"slots": 0, "priority": 0, "stay": 0, "walk": 0})
    extra_shuttles: dict[str, int] = field(default_factory=lambda: {s: 0 for s in STOPS})

    # ------------------------------------------------------------------
    def travel_time(self, stop: str) -> int:
        t = STOPS[stop]["travel"]
        if self.kantstrasse_closed and STOPS[stop]["via_kant"]:
            t += KANT_DETOUR_MIN
        return t

    def open_stops(self, accessible_only: bool = False) -> list[str]:
        return [s for s in STOPS
                if s not in self.closed_stops and (STOPS[s]["accessible"] or not accessible_only)]

    def _departures(self, stop: str, start: int):
        first = start + (-start % HEADWAY_MIN)
        for dep in range(first, start + HORIZON_MIN, HEADWAY_MIN):
            yield dep

    def _has_room(self, stop: str, dep: int, seats: int, priority: bool) -> bool:
        normal, prio = self.booked.get((stop, dep), [0, 0])
        cap_prio = int(SEATS_PER_SHUTTLE * PRIORITY_SHARE)
        cap_normal = SEATS_PER_SHUTTLE - cap_prio
        if priority and prio + seats <= cap_prio:
            return True
        return normal + seats <= cap_normal

    def _try_book(self, stop: str, dep: int, seats: int, priority: bool) -> bool:
        normal, prio = self.booked.setdefault((stop, dep), [0, 0])
        cap_prio = int(SEATS_PER_SHUTTLE * PRIORITY_SHARE)
        cap_normal = SEATS_PER_SHUTTLE - cap_prio
        if priority:
            # un prioritaire prend d'abord une place réservée, sinon une place normale
            if prio + seats <= cap_prio:
                self.booked[(stop, dep)][1] += seats
                return True
            if normal + seats <= cap_normal:
                self.booked[(stop, dep)][0] += seats
                return True
            return False
        if normal + seats <= cap_normal:
            self.booked[(stop, dep)][0] += seats
            return True
        return False

    def _least_loaded(self, stops: list[str]) -> list[str]:
        return sorted(stops, key=lambda s: self.waiting.get(s, 0))

    def queue_delay(self, stop: str) -> int:
        """Minutes avant qu'un nouveau fan (non prioritaire) puisse monter :
        les personnes déjà dans la file passent d'abord, une navette pleine toutes les HEADWAY_MIN."""
        waiting = self.waiting.get(stop, 0)
        return math.ceil(waiting / SEATS_PER_SHUTTLE) * HEADWAY_MIN

    # ------------------------------------------------------------------
    def assign_slot(self, *, train_time: str | None = None, reduced_mobility: bool = False,
                    group_size: int = 1, choice: str = "now", lang: str = "de",
                    destination: str | None = None, now: int | None = None) -> dict:
        """Renvoie un créneau. choice ∈ {"now", "stay", "walk"}."""
        t = TEXT.get(lang, TEXT["de"])
        now = _minute_now() if now is None else now
        group_size = max(1, min(int(group_size or 1), 20))

        if self.info_only:
            return {"status": "info_only", "message": t["info_only"]}

        train = _parse_hhmm(train_time)
        if train is not None and train < now - 60:
            train += 24 * 60   # match du soir, train après minuit (ex. 00:15)
        priority = train is not None or reduced_mobility

        if not priority and choice == "walk":
            self.stats["walk"] += group_size
            return {"status": "walk", "message": t["walk"]}

        start = now + (STAY_DELAY_MIN if (not priority and choice == "stay") else 0)
        if train is not None:
            candidates = [s for s in self.open_stops(reduced_mobility) if STOPS[s]["dest"] == "Hbf"] \
                or self.open_stops(reduced_mobility)
        else:
            candidates = self._least_loaded(self.open_stops(reduced_mobility))
            if destination:
                # le fan va là où est garée sa voiture, ou vers une destination précise
                candidates = [c for c in candidates if STOPS[c]["dest"] == destination] or candidates

        # Pour chaque arrêt possible : le premier départ qui a encore de la place.
        # Les non-prioritaires font la queue derrière les fans déjà à l'arrêt (comptages),
        # les prioritaires ont des places réservées et passent devant.
        # On garde l'arrêt qui arrive le plus tôt (à égalité : le moins chargé, déjà en tête).
        best = None
        for stop in candidates:
            earliest = start if priority else max(start, now + self.queue_delay(stop))
            for dep in self._departures(stop, earliest):
                if self._has_room(stop, dep, group_size, priority):
                    arrival = dep + self.travel_time(stop)
                    if best is None or arrival < best[2]:
                        best = (stop, dep, arrival)
                    break
        if best is None:
            return {"status": "full", "message": t["full"]}

        stop, dep, arrival = best
        self._try_book(stop, dep, group_size, priority)
        self.stats["slots"] += group_size
        if priority:
            self.stats["priority"] += group_size
        if not priority and choice == "stay":
            self.stats["stay"] += group_size

        if train is not None:
            ok = arrival <= train - TRAIN_BUFFER_MIN
            msg = t["train_ok"] if ok else t["train_risk"]
            status = "train_ok" if ok else "train_risk"
        elif reduced_mobility:
            msg, status = t["prio"], "priority"
        elif choice == "stay":
            msg, status = t["stay"], "stay"
        else:
            msg, status = t["now"], "now"

        return {
            "status": status,
            "message": msg,
            "stop": stop,
            "stop_name": STOPS[stop]["name"],
            "departure": _fmt(dep),
            "arrival": _fmt(arrival),
            "destination": STOPS[stop]["dest"],
            "group_size": group_size,
            "bonus": (not priority and choice == "stay"),
        }

    # ------------------------------------------------------------------
    def report_crowded(self, stop: str) -> None:
        if stop in STOPS:
            self.reports.append((time.time(), stop))

    def set_count(self, stop: str, waiting: int | None = None, boardings: int | None = None) -> None:
        if stop not in STOPS:
            return
        if waiting is not None:
            self.waiting[stop] = max(0, int(waiting))
        if boardings is not None:
            self.boardings[stop] += max(0, int(boardings))

    def dashboard(self) -> dict:
        now = time.time()
        self.reports = [r for r in self.reports if now - r[0] < REPORT_WINDOW_S]
        stops = []
        actions = []           # données brutes : le tableau de bord les traduit (DE / EN)
        recommendations = []   # même chose en texte allemand (pour l'API / les logs)
        capacity_per_hour = SEATS_PER_SHUTTLE * (60 // HEADWAY_MIN)
        for s, info in STOPS.items():
            waiting = self.waiting.get(s, 0)
            reports = sum(1 for _, r in self.reports if r == s)
            est_wait = round(waiting / capacity_per_hour * 60)
            if s in self.closed_stops:
                level, label = "closed", "Von Polizei gesperrt"
            elif waiting >= FULL_WAITING or reports >= FULL_REPORTS:
                level, label = "red", "Überlastet"
            elif waiting >= BUSY_WAITING:
                level, label = "orange", "Voll"
            else:
                level, label = "green", "Frei"
            if level == "red":
                extra = max(1, (waiting - BUSY_WAITING) // SEATS_PER_SHUTTLE)
                actions.append({"type": "extra_shuttles", "stop": s, "count": extra})
                recommendations.append(f"{extra} zusätzliche(n) Shuttle(s) zu {info['name']} schicken")
                others = [o for o in self.open_stops() if o != s and self.waiting.get(o, 0) < BUSY_WAITING]
                if others:
                    actions.append({"type": "redirect", "from": s, "to": others[0]})
                    recommendations.append(f"Nächste Fans von {s} zur Haltestelle {others[0]} lenken")
            stops.append({
                "id": s, "name": info["name"], "waiting": waiting, "boardings": self.boardings.get(s, 0),
                "reports": reports, "est_wait_min": est_wait, "level": level, "label": label,
                "travel_min": self.travel_time(s), "detour": self.travel_time(s) > info["travel"],
            })
        open_ = [x for x in stops if x["level"] != "closed"] or stops
        total_wait = sum(x["waiting"] for x in stops)
        return {
            "stops": stops,
            "actions": actions,
            "recommendations": recommendations,
            "kpi": {
                "waiting": total_wait,
                "avg_wait_min": round(sum(x["est_wait_min"] for x in open_) / len(open_)),
                "slots": self.stats["slots"], "priority": self.stats["priority"],
                "stay_bonus": self.stats["stay"], "walk": self.stats["walk"],
            },
            "police": {
                "kantstrasse_closed": self.kantstrasse_closed,
                "info_only": self.info_only,
                "closed_stops": sorted(self.closed_stops),
            },
        }


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")   # console Windows : sinon « → » fait planter print()
    st = State()
    now = 17 * 60   # 17:00, coup de sifflet final
    print(st.assign_slot(train_time="17:45", now=now))
    print(st.assign_slot(reduced_mobility=True, now=now, lang="en"))
    print(st.assign_slot(choice="stay", group_size=6, now=now))
    print(st.assign_slot(choice="walk", now=now))
    st.set_count("B", waiting=620)
    st.kantstrasse_closed = True
    print(st.assign_slot(now=now))
    print(st.dashboard()["recommendations"])
