"""Logique de Betze-Takt : attribution des créneaux et état des arrêts.

Ce module n'a aucune dépendance externe, pour pouvoir être testé seul :
    python -m backend.scheduler

Toutes les valeurs ci-dessous sont des HYPOTHÈSES de démo, à ajuster.
Aucune donnée personnelle n'est stockée : pas de nom, pas de téléphone, pas de position.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import datetime

# --- Hypothèses (à afficher sur la diapositive « Nos hypothèses ») ---------
PRIORITY_SHARE = 0.25    # part des places réservées aux prioritaires (train, mobilité réduite)
TRAIN_BUFFER_MIN = 10    # arriver à la gare au moins 10 min avant le train
STAY_DELAY_MIN = 30      # durée du Bleib-Bonus
KANT_DETOUR_MIN = 8      # détour si la Kantstraße est fermée
TRAFFIC_DELAY_MIN = 10   # retard des bus dans les bouchons d'après-match (sauf voie réservée)
HORIZON_MIN = 150        # on planifie les départs sur 2 h 30 (dernier shuttle SWK : 1 h 30 après le match)
BUSY_WAIT_MIN = 10       # attente estimée >= 10 min : arrêt « voll » (orange)
FULL_WAIT_MIN = 20       # attente estimée >= 20 min : arrêt « überlastet » (rouge)
FULL_REPORTS = 5         # ou 5 signalements « Arrêt bondé » en 10 min
REPORT_WINDOW_S = 600    # on garde les signalements 10 minutes

# --- Les 10 arrêts autour du Fritz-Walter-Stadion ---------------------------
# source : « SWK » = cité sur swk-kl.de (shuttle stade), « Linie » = arrêt de bus réel du Betzenberg,
#          « Annahme » = hypothèse de l'équipe. Coordonnées APPROXIMATIVES (pour la carte de démo).
# seats = places par bus, headway = un départ toutes les N minutes (lignes renforcées les jours de match), walk = minutes à pied depuis le stade,
# share = part des fans en bus qui utilisent cet arrêt (simulation).
STOPS = {
    "A": {"name": "Kantstraße (Tankstelle)", "dest": "P+R KL-Ost", "kind": "Shuttle", "line": "Shuttle KL-Ost/Schweinsdell",
          "travel": 14, "accessible": True, "via_kant": True, "seats": 110, "headway": 3, "walk": 6,
          "lat": 49.4352, "lon": 7.7838, "share": 0.20, "source": "SWK"},
    "B": {"name": "Fritz-Walter-Str. / Hegelstraße", "dest": "P+R Uni", "kind": "Shuttle", "line": "Shuttle Universität",
          "travel": 15, "accessible": True, "via_kant": False, "seats": 110, "headway": 3, "walk": 4,
          "lat": 49.4322, "lon": 7.7790, "share": 0.17, "source": "SWK"},
    "C": {"name": "Stadion Nord (Sonderbus)", "dest": "Hbf", "kind": "Sonderbus", "line": "Sonderbus Hauptbahnhof",
          "travel": 6, "accessible": True, "via_kant": True, "seats": 100, "headway": 4, "walk": 3,
          "lat": 49.4365, "lon": 7.7760, "share": 0.10, "source": "Annahme"},
    "D": {"name": "Betzenberg", "dest": "Stadtmitte", "kind": "Linienbus", "line": "Linie 105",
          "travel": 9, "accessible": True, "via_kant": False, "seats": 70, "headway": 6, "walk": 5,
          "lat": 49.4330, "lon": 7.7735, "share": 0.07, "source": "Linie"},
    "E": {"name": "Lassallestraße", "dest": "Hbf", "kind": "Linienbus", "line": "Linie 105",
          "travel": 7, "accessible": False, "via_kant": True, "seats": 70, "headway": 6, "walk": 7,
          "lat": 49.4318, "lon": 7.7742, "share": 0.05, "source": "Linie"},
    "F": {"name": "Leibnizstraße", "dest": "Stadtmitte", "kind": "Linienbus", "line": "Linie 107",
          "travel": 10, "accessible": False, "via_kant": True, "seats": 70, "headway": 8, "walk": 8,
          "lat": 49.4305, "lon": 7.7810, "share": 0.05, "source": "Linie"},
    "G": {"name": "Voltairestraße", "dest": "Universität", "kind": "Linienbus", "line": "Linie 106",
          "travel": 14, "accessible": True, "via_kant": False, "seats": 70, "headway": 8, "walk": 9,
          "lat": 49.4298, "lon": 7.7770, "share": 0.05, "source": "Linie"},
    "H": {"name": "Barbarossastraße", "dest": "Stadtmitte", "kind": "Linienbus", "line": "Linie 102",
          "travel": 11, "accessible": True, "via_kant": False, "seats": 70, "headway": 8, "walk": 10,
          "lat": 49.4382, "lon": 7.7805, "share": 0.05, "source": "Annahme"},
    "I": {"name": "Trippstadter Straße", "dest": "Universität", "kind": "Linienbus", "line": "Linie 115",
          "travel": 12, "accessible": True, "via_kant": False, "seats": 70, "headway": 8, "walk": 11,
          "lat": 49.4300, "lon": 7.7700, "share": 0.06, "source": "Linie"},
    "J": {"name": "Hauptbahnhof (Busbahnhof)", "dest": "Stadtmitte", "kind": "Linienbus", "line": "Linien 102 / 105 / 107",
          "travel": 5, "accessible": True, "via_kant": False, "seats": 80, "headway": 3, "walk": 12,
          "lat": 49.4357, "lon": 7.7688, "share": 0.20, "source": "SWK"},
}
STADIUM = {"name": "Fritz-Walter-Stadion", "lat": 49.4347, "lon": 7.7767}
DESTINATIONS = ["Hbf", "Stadtmitte", "P+R KL-Ost", "P+R Uni", "Universität"]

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


def capacity_per_hour(stop: str) -> int:
    s = STOPS[stop]
    return s["seats"] * 60 // s["headway"]


def priority_seats(stop: str) -> int:
    return int(STOPS[stop]["seats"] * PRIORITY_SHARE)


@dataclass
class State:
    kantstrasse_closed: bool = False
    bus_lane: bool = False   # voie réservée aux navettes (décision police / ville)
    info_only: bool = False
    closed_stops: set[str] = field(default_factory=set)
    waiting: dict[str, int] = field(default_factory=lambda: {s: 0 for s in STOPS})
    boardings: dict[str, int] = field(default_factory=lambda: {s: 0 for s in STOPS})
    reports: list[tuple[float, str]] = field(default_factory=list)   # (horodatage, arrêt)
    # places réservées : (arrêt, minute de départ) -> [places normales, places prioritaires]
    booked: dict[tuple[str, int], list[int]] = field(default_factory=dict)
    # personnes (taille des groupes) par choix entré sur la page fan
    stats: dict[str, int] = field(default_factory=lambda: {
        "requests": 0, "slots": 0, "now": 0, "priority": 0, "stay": 0, "walk": 0, "full": 0, "info_only": 0})
    # fans inscrits par l'appli : (arrêt, attend à partir de, jusqu'au départ, personnes) en minutes de la journée
    app_fans: list[tuple[str, int, int, int]] = field(default_factory=list)

    # ------------------------------------------------------------------
    def travel_time(self, stop: str) -> int:
        t = STOPS[stop]["travel"]
        if not self.bus_lane:
            t += TRAFFIC_DELAY_MIN
        if self.kantstrasse_closed and STOPS[stop]["via_kant"]:
            t += KANT_DETOUR_MIN
        return t

    def open_stops(self, accessible_only: bool = False) -> list[str]:
        return [s for s in STOPS
                if s not in self.closed_stops and (STOPS[s]["accessible"] or not accessible_only)]

    def _departures(self, stop: str, start: int):
        h = STOPS[stop]["headway"]
        first = start + (-start % h)
        yield from range(first, start + HORIZON_MIN, h)

    def _caps(self, stop: str) -> tuple[int, int]:
        cap_prio = priority_seats(stop)
        return STOPS[stop]["seats"] - cap_prio, cap_prio

    def _has_room(self, stop: str, dep: int, seats: int, priority: bool) -> bool:
        normal, prio = self.booked.get((stop, dep), [0, 0])
        cap_normal, cap_prio = self._caps(stop)
        if priority and prio + seats <= cap_prio:
            return True
        return normal + seats <= cap_normal

    def _try_book(self, stop: str, dep: int, seats: int, priority: bool) -> bool:
        normal, prio = self.booked.setdefault((stop, dep), [0, 0])
        cap_normal, cap_prio = self._caps(stop)
        if priority and prio + seats <= cap_prio:   # un prioritaire prend d'abord une place réservée
            self.booked[(stop, dep)][1] += seats
            return True
        if normal + seats <= cap_normal:
            self.booked[(stop, dep)][0] += seats
            return True
        return False

    def app_waiting(self, stop: str, now: int | None = None) -> int:
        """Fans inscrits par l'appli qui attendent en ce moment à l'arrêt (arrivés, bus pas encore parti)."""
        now = _minute_now() if now is None else now
        return sum(n for s, start, until, n in self.app_fans if s == stop and start <= now < until)

    def total_waiting(self, stop: str, now: int | None = None) -> int:
        """Comptage des capteurs + fans inscrits par l'appli."""
        return self.waiting.get(stop, 0) + self.app_waiting(stop, now)

    def queue_delay(self, stop: str, now: int | None = None) -> int:
        """Minutes avant qu'un nouveau fan (non prioritaire) puisse monter :
        les personnes déjà dans la file passent d'abord, un bus plein toutes les `headway` minutes."""
        s = STOPS[stop]
        return math.ceil(self.total_waiting(stop, now) / s["seats"]) * s["headway"]

    def est_wait(self, stop: str, now: int | None = None) -> int:
        return round(self.total_waiting(stop, now) / capacity_per_hour(stop) * 60)

    # ------------------------------------------------------------------
    def assign_slot(self, *, train_time: str | None = None, reduced_mobility: bool = False,
                    group_size: int = 1, choice: str = "now", lang: str = "de",
                    destination: str | None = None, now: int | None = None) -> dict:
        """Renvoie un créneau. choice ∈ {"now", "stay", "walk"}. `now` = minute de la journée."""
        t = TEXT.get(lang, TEXT["de"])
        now = _minute_now() if now is None else now
        group_size = max(1, min(int(group_size or 1), 20))

        self.stats["requests"] += group_size
        if self.info_only:
            self.stats["info_only"] += group_size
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
            candidates = sorted(self.open_stops(reduced_mobility), key=lambda c: self.est_wait(c, now))
            if destination:
                # le fan va là où est garée sa voiture, ou vers une destination précise
                candidates = [c for c in candidates if STOPS[c]["dest"] == destination] or candidates

        # Pour chaque arrêt possible : le premier départ qui a encore de la place.
        # Le fan doit d'abord marcher jusqu'à l'arrêt ; les non-prioritaires font ensuite la queue
        # derrière les fans déjà comptés, les prioritaires ont des places réservées et passent devant.
        # On garde l'arrêt qui arrive le plus tôt (à égalité : le moins chargé, déjà en tête).
        best = None
        for stop in candidates:
            at_stop = start + STOPS[stop]["walk"]
            earliest = at_stop if priority else max(at_stop, now + self.queue_delay(stop, now))
            for dep in self._departures(stop, earliest):
                if self._has_room(stop, dep, group_size, priority):
                    arrival = dep + self.travel_time(stop)
                    if best is None or arrival < best[2]:
                        best = (stop, dep, arrival)
                    break
        if best is None:
            self.stats["full"] += group_size
            return {"status": "full", "message": t["full"]}

        stop, dep, arrival = best
        self._try_book(stop, dep, group_size, priority)
        # Le fan compte dans « Wartende » dès qu'il a son créneau (en route vers l'arrêt), jusqu'au départ du bus,
        # pour que le tableau de bord réagisse tout de suite. Bleib-Bonus : seulement après les 30 min au stade.
        wait_from = start
        self.app_fans.append((stop, wait_from, dep, group_size))
        self.stats["slots"] += group_size
        if priority:
            self.stats["priority"] += group_size
        elif choice == "stay":
            self.stats["stay"] += group_size
        else:
            self.stats["now"] += group_size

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

        info = STOPS[stop]
        return {
            "status": status,
            "message": msg,
            "stop": stop,
            "stop_name": info["name"],
            "line": info["line"],
            "walk_min": info["walk"],
            "departure": _fmt(dep),
            "arrival": _fmt(arrival),
            "destination": info["dest"],
            "group_size": group_size,
            "bonus": (not priority and choice == "stay"),
            "wait_from": wait_from,     # minute de la journée : compté dans « Wartende » à partir de là
            "wait_until": dep,          # minute de la journée : départ du bus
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

    def level(self, stop: str, reports: int = 0, now: int | None = None) -> str:
        if stop in self.closed_stops:
            return "closed"
        w = self.est_wait(stop, now)
        if w >= FULL_WAIT_MIN or reports >= FULL_REPORTS:
            return "red"
        if w >= BUSY_WAIT_MIN:
            return "orange"
        return "green"

    def bookings(self, stop: str, now_minute: int | None = None) -> tuple[int, int | None]:
        """Places réservées par Betze-Takt à cet arrêt pour les départs à venir, et le prochain départ réservé."""
        now_minute = _minute_now() if now_minute is None else now_minute
        upcoming = [(dep, n + p) for (s, dep), (n, p) in self.booked.items() if s == stop and dep >= now_minute and n + p]
        return sum(x for _, x in upcoming), (min(d for d, _ in upcoming) if upcoming else None)

    def dashboard(self, now_minute: int | None = None) -> dict:
        now_minute = _minute_now() if now_minute is None else now_minute
        nm = now_minute
        now = time.time()
        self.reports = [r for r in self.reports if now - r[0] < REPORT_WINDOW_S]
        labels = {"closed": "Von Polizei gesperrt", "red": "Überlastet", "orange": "Voll", "green": "Frei"}
        any_red = False
        stops = []
        actions = []           # données brutes : le tableau de bord les traduit (DE / EN)
        recommendations = []   # même chose en texte allemand (pour l'API / les logs)
        for s, info in STOPS.items():
            waiting_app = self.app_waiting(s, nm)
            waiting = self.waiting.get(s, 0) + waiting_app
            reports = sum(1 for _, r in self.reports if r == s)
            level = self.level(s, reports, nm)
            if level == "red":
                any_red = True
                # assez de bus pour ramener l'attente sous FULL_WAIT_MIN
                ok_people = info["seats"] * FULL_WAIT_MIN // info["headway"]
                extra = max(1, math.ceil((waiting - ok_people) / info["seats"]))
                actions.append({"type": "extra_shuttles", "stop": s, "count": extra})
                recommendations.append(f"{extra} zusätzliche(n) Bus(se) zu {info['name']} schicken")
                calm = [o for o in self.open_stops() if o != s and self.est_wait(o, nm) < BUSY_WAIT_MIN]
                calm.sort(key=lambda o: (STOPS[o]["dest"] != info["dest"], self.est_wait(o, nm)))
                if calm:
                    actions.append({"type": "redirect", "from": s, "to": calm[0]})
                    recommendations.append(f"Nächste Fans von {s} zur Haltestelle {calm[0]} ({STOPS[calm[0]]['name']}) lenken")
            booked_n, next_dep = self.bookings(s, now_minute)
            stops.append({
                "id": s, "name": info["name"], "dest": info["dest"], "kind": info["kind"], "line": info["line"],
                "lat": info["lat"], "lon": info["lon"], "walk_min": info["walk"], "accessible": info["accessible"],
                "source": info["source"], "capacity_per_hour": capacity_per_hour(s),
                "waiting": waiting, "waiting_sensor": self.waiting.get(s, 0), "waiting_app": waiting_app,
                "boardings": self.boardings.get(s, 0),
                "reports": reports, "est_wait_min": self.est_wait(s, nm), "level": level, "label": labels[level],
                "travel_min": self.travel_time(s), "detour": self.kantstrasse_closed and info["via_kant"], "via_kant": info["via_kant"],
                "booked": booked_n,
                "next_departure": _fmt(next_dep) if next_dep is not None else None,
            })
        if any_red and not self.bus_lane:
            actions.append({"type": "bus_lane", "minutes": TRAFFIC_DELAY_MIN})
            recommendations.append(f"Busspur für Shuttles freigeben (−{TRAFFIC_DELAY_MIN} Min. pro Fahrt)")
        open_ = [x for x in stops if x["level"] != "closed"] or stops
        total_wait = sum(x["waiting"] for x in stops)
        # attente moyenne pondérée par le nombre de personnes qui attendent
        avg = round(sum(x["est_wait_min"] * x["waiting"] for x in open_) / total_wait) if total_wait else 0
        return {
            "stops": stops,
            "stadium": STADIUM,
            "actions": actions,
            "recommendations": recommendations,
            "kpi": {
                "waiting": total_wait,
                "waiting_app": sum(x["waiting_app"] for x in stops),
                "avg_wait_min": avg,
                # ce que les fans ont entré sur la page fan (en personnes)
                "requests": self.stats["requests"], "slots": self.stats["slots"],
                "now": self.stats["now"], "stay_bonus": self.stats["stay"],
                "priority": self.stats["priority"], "walk": self.stats["walk"],
                "full": self.stats["full"], "info_only": self.stats["info_only"],
                "reports": len(self.reports),
            },
            "police": {
                "kantstrasse_closed": self.kantstrasse_closed,
                "bus_lane": self.bus_lane,
                "info_only": self.info_only,
                "closed_stops": sorted(self.closed_stops),
            },
        }


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")   # console Windows : sinon « → » fait planter print()
    st = State()
    now = 17 * 60 + 20   # 17:20, coup de sifflet final (match à 15:30)
    print(st.assign_slot(train_time="18:12", now=now))
    print(st.assign_slot(reduced_mobility=True, now=now, lang="en"))
    print(st.assign_slot(choice="stay", group_size=6, now=now))
    print(st.assign_slot(choice="walk", now=now))
    st.set_count("A", waiting=1800)
    st.kantstrasse_closed = True
    print(st.assign_slot(destination="P+R KL-Ost", now=now))
    print(st.dashboard()["recommendations"])
