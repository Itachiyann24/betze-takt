"""Accès à la base SQLite (schéma : db/schema.sql). Aucune donnée personnelle."""
from __future__ import annotations

import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from .scheduler import STOPS

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "db" / "schema.sql"
DEFAULT_DB = Path(os.environ.get("BETZE_DB", ROOT / "betze_takt.db"))   # BETZE_DB : autre fichier (tests)
SCHEMA_VERSION = 4


@contextmanager
def connect(path: Path | None = None):
    """Ouvre la base, valide les écritures, puis FERME la connexion."""
    con = sqlite3.connect(path or DEFAULT_DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init(path: Path | None = None) -> None:
    """Crée les tables. Une ancienne base (autre version du schéma) est recréée : ce ne sont que des données de démo."""
    path = path or DEFAULT_DB
    with connect(path) as con:
        version = con.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, SCHEMA_VERSION) or (version == 0 and _has_tables(path)):
        path.unlink(missing_ok=True)
    with connect(path) as con:
        con.executescript(SCHEMA.read_text(encoding="utf-8"))
        con.executemany(
            "INSERT OR REPLACE INTO stops VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(sid, s["name"], s["dest"], s["kind"], s["line"], s["lat"], s["lon"], s["walk"], s["seats"],
              s["headway"], int(s["accessible"]), int(s["via_kant"]), s["source"]) for sid, s in STOPS.items()],
        )


def _has_tables(path: Path) -> bool:
    with connect(path) as con:
        return con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0] > 0


def seed_simulations(path: Path | None = None, force: bool = False) -> None:
    """Enregistre les deux courbes simulées (SANS et AVEC Betze-Takt) si elles n'existent pas encore."""
    from simulation.crowd import ATTENDANCE, simulate   # import ici : la simulation dépend du scheduler

    with connect(path) as con:
        if force:
            con.execute("DELETE FROM matches WHERE kind IN ('reference', 'forecast')")
        elif con.execute("SELECT COUNT(*) FROM matches WHERE kind = 'reference'").fetchone()[0]:
            return
        for kind, label, with_betze in (
            ("reference", "Referenz: ohne Betze-Takt (simuliert)", False),
            ("forecast", "Prognose: mit Betze-Takt (simuliert)", True),
        ):
            sim = simulate(with_betze)
            cur = con.execute(
                "INSERT INTO matches (label, kind, attendance, bus_fans, created_ts) VALUES (?,?,?,?,?)",
                (label, kind, ATTENDANCE, sim["summary"]["bus_fans"], time.time()),
            )
            mid = cur.lastrowid
            con.executemany(
                "INSERT INTO sim_series VALUES (?,?,?,?,?)",
                [(mid, t, sid, v["waiting"][t], v["boardings"][t])
                 for sid, v in sim["stops"].items() for t in sim["minutes"]],
            )


def new_live_match(whistle_ts: float, whistle_clock: str, path: Path | None = None) -> int:
    with connect(path) as con:
        cur = con.execute(
            "INSERT INTO matches (label, kind, whistle_ts, whistle_clock, created_ts) VALUES (?,?,?,?,?)",
            (f"Heute live (Abpfiff {whistle_clock})", "live", whistle_ts, whistle_clock, time.time()),
        )
        return cur.lastrowid


def history(match_id: int, path: Path | None = None, now_minute: float | None = None) -> dict:
    """Tout ce qu'il faut pour les graphiques du tableau de bord.

    « Wartende » = comptages des capteurs + fans inscrits par l'appli (de leur arrivée à l'arrêt
    jusqu'au départ de leur bus, colonnes slots.wait_from / wait_until). now_minute = minutes depuis le coup de sifflet.
    """
    with connect(path) as con:
        live = con.execute(
            "SELECT minute, stop_id, waiting FROM v_live_per_minute WHERE match_id = ? ORDER BY minute", (match_id,)
        ).fetchall()
        sims = {}
        for kind in ("reference", "forecast"):
            row = con.execute("SELECT id, label FROM matches WHERE kind = ? ORDER BY id DESC LIMIT 1", (kind,)).fetchone()
            if row:
                tot = con.execute(
                    "SELECT minute, waiting FROM v_total_per_minute WHERE match_id = ? ORDER BY minute", (row["id"],)
                ).fetchall()
                sims[kind] = {"label": row["label"], "minutes": [r["minute"] for r in tot],
                              "total": [r["waiting"] for r in tot]}
        slots = con.execute(
            "SELECT bucket, kind, fans FROM v_slots_per_5min WHERE match_id = ? ORDER BY bucket", (match_id,)
        ).fetchall()
        events = con.execute(
            "SELECT minute, action, value, admin FROM police_events WHERE match_id = ? ORDER BY ts", (match_id,)
        ).fetchall()
        app = con.execute(
            "SELECT stop_id, wait_from, wait_until, group_size FROM slots "
            "WHERE match_id = ? AND stop_id IS NOT NULL AND wait_from IS NOT NULL", (match_id,)
        ).fetchall()
        recent = con.execute(
            "SELECT minute, status, stop_id, departure, group_size FROM slots WHERE match_id = ? ORDER BY ts DESC LIMIT 12",
            (match_id,),
        ).fetchall()

    minutes = {r["minute"] for r in live}
    if now_minute is not None:                      # toutes les minutes du match jusqu'à maintenant
        minutes |= set(range(0, int(now_minute) + 1))
    else:
        minutes |= {m for r in app for m in range(int(r["wait_from"]), int(r["wait_until"]))}
    minutes = sorted(minutes)
    index = {m: i for i, m in enumerate(minutes)}
    per_stop = {sid: [None] * len(minutes) for sid in STOPS}
    for r in live:
        per_stop[r["stop_id"]][index[r["minute"]]] = r["waiting"]
    # dernière valeur connue pour les minutes sans comptage d'un arrêt
    for series in per_stop.values():
        last = 0
        for i, v in enumerate(series):
            last = v if v is not None else last
            series[i] = last
    # fans de l'appli qui attendent à chaque minute
    app_stop = {sid: [0] * len(minutes) for sid in STOPS}
    for r in app:
        for i, m in enumerate(minutes):
            if r["wait_from"] <= m < r["wait_until"]:
                app_stop[r["stop_id"]][i] += r["group_size"]
    for sid in STOPS:
        per_stop[sid] = [a + b for a, b in zip(per_stop[sid], app_stop[sid])]
    total = [sum(per_stop[s][i] for s in STOPS) for i in range(len(minutes))]
    app_total = [sum(app_stop[s][i] for s in STOPS) for i in range(len(minutes))]

    buckets = sorted({r["bucket"] for r in slots})
    by_kind = {k: [0] * len(buckets) for k in ("now", "stay", "priority", "walk")}
    for r in slots:
        if r["kind"] in by_kind:
            by_kind[r["kind"]][buckets.index(r["bucket"])] = r["fans"]

    return {
        "live": {"minutes": minutes, "total": total, "app_total": app_total, "stops": per_stop},
        **sims,
        "slots": {"buckets": buckets, **by_kind},
        "events": [dict(e) for e in events],
        "recent_slots": [dict(r) for r in recent],   # les dernières demandes des fans (anonymes)
    }
