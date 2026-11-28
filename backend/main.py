"""API Betze-Takt (FastAPI).

Lancer depuis la racine du dépôt :
    uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

Puis ouvrir :
    http://localhost:8000/          → page fan
    http://localhost:8000/dashboard → tableau de bord (police, ville, SWK)
    http://localhost:8000/docs      → documentation interactive de l'API
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .scheduler import STOPS, State

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
DB = ROOT / "betze_takt.db"

# Fail fast: refuse to start if the configuration is broken.
for _page in ("fan.html", "dashboard.html"):
    if not (STATIC / _page).is_file():
        raise RuntimeError(f"Missing static page: {STATIC / _page}")
if not STOPS:
    raise RuntimeError("No shuttle stop configured in backend/scheduler.py")

app = FastAPI(title="Betze-Takt", description="Étaler les départs après les matchs au Betze")
state = State()


# --- Base SQLite : un simple journal, SANS donnée personnelle ---------------
@contextmanager
def db():
    """Ouvre la base, valide les écritures, puis FERME la connexion
    (« with sqlite3.connect() » seul valide mais ne ferme jamais)."""
    con = sqlite3.connect(DB)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS slots (ts REAL, status TEXT, stop TEXT, departure TEXT, group_size INT)")
        con.execute("CREATE TABLE IF NOT EXISTS counts (ts REAL, stop TEXT, waiting INT, boardings INT)")
        con.execute("CREATE TABLE IF NOT EXISTS reports (ts REAL, stop TEXT)")
        yield con
        con.commit()
    finally:
        con.close()


# --- Modèles de requêtes -----------------------------------------------------
class SlotRequest(BaseModel):
    train_time: Optional[str] = Field(None, pattern=r"^(([01]?\d|2[0-3]):[0-5]\d)?$",
                                      description="Heure du train, format HH:MM, ou vide")
    reduced_mobility: bool = False
    group_size: int = Field(1, ge=1, le=20)
    choice: str = Field("now", pattern="^(now|stay|walk)$")
    destination: Optional[str] = Field(None, description="Hbf, P+R Ost ou Innenstadt")
    lang: str = Field("de", pattern="^(de|en)$")


class ReportRequest(BaseModel):
    stop: str


class CountRequest(BaseModel):
    stop: str
    waiting: Optional[int] = Field(None, ge=0, description="Personnes qui attendent")
    boardings: Optional[int] = Field(None, ge=0, description="Montées depuis le dernier envoi")


class PoliceRequest(BaseModel):
    kantstrasse_closed: Optional[bool] = None
    info_only: Optional[bool] = None
    close_stop: Optional[str] = None
    open_stop: Optional[str] = None


# --- Anti-abus : un signalement « Arrêt bondé » toutes les 2 min par appareil --
REPORT_COOLDOWN_S = 120
_last_report: dict[str, float] = {}


def _client_key(request: Request) -> str:
    """Adresse de l'appareil. Derrière ngrok, request.client.host est l'adresse de ngrok
    pour TOUS les fans : on lit donc d'abord l'en-tête X-Forwarded-For.
    Gardée seulement en mémoire, jamais écrite dans la base."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "?"


# --- Pages -----------------------------------------------------------------
@app.get("/", include_in_schema=False)
def fan_page():
    return FileResponse(STATIC / "fan.html")


@app.get("/dashboard", include_in_schema=False)
def dashboard_page():
    return FileResponse(STATIC / "dashboard.html")


# --- API -------------------------------------------------------------------
@app.get("/api/stops")
def list_stops():
    return [{"id": k, **v} for k, v in STOPS.items()]


@app.post("/api/slot")
def get_slot(req: SlotRequest):
    result = state.assign_slot(
        train_time=req.train_time, reduced_mobility=req.reduced_mobility,
        group_size=req.group_size, choice=req.choice, destination=req.destination, lang=req.lang,
    )
    with db() as con:
        con.execute("INSERT INTO slots VALUES (?,?,?,?,?)",
                    (time.time(), result["status"], result.get("stop"), result.get("departure"), req.group_size))
    return result


@app.post("/api/report")
def report(req: ReportRequest, request: Request):
    if req.stop not in STOPS:
        raise HTTPException(404, "Unknown stop")
    key = _client_key(request)
    now = time.time()
    if now - _last_report.get(key, 0) < REPORT_COOLDOWN_S:
        return {"ok": False, "message": "Danke, schon gemeldet! / Thanks, already reported!"}
    # on oublie les anciens appareils pour que la mémoire ne grossisse pas pendant le match
    for k in [k for k, t in _last_report.items() if now - t >= REPORT_COOLDOWN_S]:
        del _last_report[k]
    _last_report[key] = now
    state.report_crowded(req.stop)
    with db() as con:
        con.execute("INSERT INTO reports VALUES (?,?)", (time.time(), req.stop))
    return {"ok": True, "message": "Danke! / Thanks!"}


@app.post("/api/count")
def count(req: CountRequest):
    """Appelé par la simulation (simulation/fake_counts.py) ou par le boîtier KL-Notnetz."""
    if req.stop not in STOPS:
        raise HTTPException(404, "Unknown stop")
    state.set_count(req.stop, waiting=req.waiting, boardings=req.boardings)
    with db() as con:
        con.execute("INSERT INTO counts VALUES (?,?,?,?)", (time.time(), req.stop, req.waiting, req.boardings))
    return {"ok": True}


@app.post("/api/police")
def police(req: PoliceRequest):
    """Interrupteurs réservés à la police / la ville. (Pour la démo : pas d'authentification.)"""
    if req.kantstrasse_closed is not None:
        state.kantstrasse_closed = req.kantstrasse_closed
    if req.info_only is not None:
        state.info_only = req.info_only
    if req.close_stop in STOPS:
        state.closed_stops.add(req.close_stop)
    if req.open_stop in STOPS:
        state.closed_stops.discard(req.open_stop)
    return state.dashboard()["police"]


@app.get("/api/dashboard")
def dashboard():
    return state.dashboard()


@app.post("/api/reset")
def reset():
    """Remet la démo à zéro."""
    global state
    state = State()
    _last_report.clear()
    return {"ok": True}
