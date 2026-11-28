"""API Betze-Takt (FastAPI).

Lancer depuis la racine du dépôt :
    uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

Puis ouvrir :
    http://localhost:8000/          → page fan
    http://localhost:8000/dashboard → tableau de bord (police, ville, SWK)
    http://localhost:8000/qr        → QR codes à imprimer / projeter
    http://localhost:8000/docs      → documentation interactive de l'API
"""
from __future__ import annotations

import hmac
import io
import os
import time
from datetime import datetime
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, db
from .scheduler import DESTINATIONS, STOPS, State

ROOT = db.ROOT
STATIC = ROOT / "static"


def _load_env() -> None:
    """Lit .env (KEY=valeur) sans dépendance. Les variables déjà définies gardent leur valeur."""
    env = ROOT / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()
# Clé machine (scripts : fake_counts.py --reset, boîtier). Les personnes se connectent avec un compte admin.
POLICE_KEY = os.environ.get("POLICE_KEY", "")
# Adresse publique fixe (domaine ngrok) : les QR codes envoient ici. PUBLIC_URL dans .env pour la changer.
DEFAULT_PUBLIC_URL = "https://overshoot-saline-debtor.ngrok-free.dev"
PUBLIC_URL = os.environ.get("PUBLIC_URL", DEFAULT_PUBLIC_URL).rstrip("/")
SESSION_COOKIE = "betze_admin"
# Connexion au tableau de bord : désactivée par défaut (la police ouvre /dashboard sans s'identifier).
# DASHBOARD_LOGIN=1 dans .env pour exiger un compte admin (python -m tools.admin add <nom>).
LOGIN_REQUIRED = os.environ.get("DASHBOARD_LOGIN", "").strip().lower() in ("1", "true", "yes", "ja", "on")
OPEN_USER = "Polizei"   # nom inscrit dans le journal quand la connexion est désactivée

# Fail fast: refuse to start if the configuration is broken.
for _page in ("fan.html", "dashboard.html", "qr.html"):
    if not (STATIC / _page).is_file():
        raise RuntimeError(f"Missing static page: {STATIC / _page}")
if not STOPS:
    raise RuntimeError("No shuttle stop configured in backend/scheduler.py")

app = FastAPI(title="Betze-Takt", description="Abfahrten nach dem Spiel am Betze entzerren")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
state = State()


# --- Horloge de démo -----------------------------------------------------------
# Tout (créneaux, comptages, graphiques) suit cette horloge. speed = 10 → 1 minute réelle = 10 minutes de match,
# pour montrer au jury 1 h 30 de départs en 9 minutes.
class Clock:
    def __init__(self, whistle_clock: Optional[str] = None, speed: float = 1.0):
        now = datetime.now()
        if whistle_clock:
            h, m = (int(x) for x in whistle_clock.split(":"))
        else:
            h, m = now.hour, now.minute
        self.whistle_minute = h * 60 + m          # minute de la journée du coup de sifflet
        self.whistle_clock = f"{h:02d}:{m:02d}"
        self.real_start = time.time()
        self.speed = speed

    def minutes_since_whistle(self) -> float:
        return (time.time() - self.real_start) * self.speed / 60

    def minute_of_day(self) -> int:
        return int(self.whistle_minute + self.minutes_since_whistle())

    def as_dict(self) -> dict:
        m = self.minute_of_day()
        return {"whistle": self.whistle_clock, "speed": self.speed,
                "minute": round(self.minutes_since_whistle(), 2),
                "clock": f"{(m // 60) % 24:02d}:{m % 60:02d}"}


clock = Clock()
db.init()
db.seed_simulations()
# Premier compte admin depuis .env (ADMIN_USER / ADMIN_PASSWORD), seulement s'il n'y en a encore aucun.
if os.environ.get("ADMIN_USER") and os.environ.get("ADMIN_PASSWORD") and not auth.list_admins():
    auth.create_admin(os.environ["ADMIN_USER"], os.environ["ADMIN_PASSWORD"])
match_id = db.new_live_match(time.time(), clock.whistle_clock)


# --- Foule intégrée (une seule logique pour toutes les pages) --------------------
# Avec DEMO_CROWD=1, sans capteur ni fake_counts.py, le serveur calcule lui-même la foule à chaque arrêt avec le
# modèle de simulation/crowd.py (courbe « avec Betze-Takt »), sur la même horloge de démo que tout le reste.
# La voie réservée et les arrêts fermés sont pris en compte. Dès que de vrais comptages arrivent
# (POST /api/count(s)), ils remplacent la foule intégrée pendant EXTERNAL_TIMEOUT_S secondes.
# Désactivée par défaut : le tableau de bord ne montre que les vraies données (fans de l'appli, comptages).
DEMO_CROWD = os.environ.get("DEMO_CROWD", "0").strip().lower() in ("1", "true", "yes", "ja", "on")
EXTERNAL_TIMEOUT_S = 60
_crowd = {"jam": None, "lane": None, "mix": 0.0, "mix_ts": time.time(), "last_saved": -1, "external_ts": 0.0}


def _crowd_curves():
    if _crowd["jam"] is None:
        from simulation.crowd import simulate
        _crowd["jam"] = simulate(with_betze=True)
        _crowd["lane"] = simulate(with_betze=True, bus_lane=True)
    return _crowd["jam"], _crowd["lane"]


def _crowd_at(minute: float) -> dict[str, int]:
    """Personnes qui attendent à chaque arrêt à cette minute (depuis le coup de sifflet), selon le modèle."""
    jam, lane = _crowd_curves()
    n = len(jam["minutes"])
    if minute < 0 or minute >= n:
        return {sid: 0 for sid in STOPS}
    i, frac = int(minute), minute - int(minute)
    j = min(i + 1, n - 1)
    mix = _crowd["mix"]
    out = {}
    for sid in STOPS:
        if sid in state.closed_stops:          # arrêt fermé par la police : plus personne n'y attend
            out[sid] = 0
            continue
        a = jam["stops"][sid]["waiting"][i] * (1 - frac) + jam["stops"][sid]["waiting"][j] * frac
        b = lane["stops"][sid]["waiting"][i] * (1 - frac) + lane["stops"][sid]["waiting"][j] * frac
        out[sid] = max(0, round(a * (1 - mix) + b * mix))
    return out


def _update_crowd() -> None:
    """Appelé avant chaque lecture : met à jour la foule intégrée et l'enregistre une fois par minute de match."""
    if not DEMO_CROWD or time.time() - _crowd["external_ts"] < EXTERNAL_TIMEOUT_S:
        return
    now = time.time()
    # voie réservée : effet progressif (~20 s réelles), comme dans fake_counts.py
    target = 1.0 if state.bus_lane else 0.0
    _crowd["mix"] += (target - _crowd["mix"]) * min(1.0, (now - _crowd["mix_ts"]) / 20)
    _crowd["mix_ts"] = now
    minute = clock.minutes_since_whistle()
    for sid, w in _crowd_at(minute).items():
        state.waiting[sid] = w
    # graphiques : une ligne par minute de match (et les minutes manquées si personne n'a regardé)
    last = _crowd["last_saved"]
    upto = min(int(minute), len(_crowd_curves()[0]["minutes"]) - 1)
    if upto > last:
        rows = []
        for m in range(last + 1, upto + 1):
            rows += [(match_id, now, float(m), sid, w, 0) for sid, w in _crowd_at(m).items()]
        with db.connect() as con:
            con.executemany("INSERT INTO counts (match_id, ts, minute, stop_id, waiting, boardings) VALUES (?,?,?,?,?,?)", rows)
        _crowd["last_saved"] = upto


# --- Modèles de requêtes -----------------------------------------------------
class SlotRequest(BaseModel):
    train_time: Optional[str] = Field(None, pattern=r"^(([01]?\d|2[0-3]):[0-5]\d)?$",
                                      description="Heure du train, format HH:MM, ou vide")
    reduced_mobility: bool = False
    group_size: int = Field(1, ge=1, le=20)
    choice: str = Field("now", pattern="^(now|stay|walk)$")
    destination: Optional[str] = Field(None, description=" / ".join(DESTINATIONS))
    lang: str = Field("de", pattern="^(de|en)$")


class ReportRequest(BaseModel):
    stop: str


class CountRequest(BaseModel):
    stop: str
    waiting: Optional[int] = Field(None, ge=0, description="Personnen, die warten")
    boardings: Optional[int] = Field(None, ge=0, description="Einstiege seit der letzten Meldung")


class CountBatch(BaseModel):
    counts: List[CountRequest] = Field(..., max_length=len(STOPS) * 2)


class PoliceRequest(BaseModel):
    kantstrasse_closed: Optional[bool] = None
    bus_lane: Optional[bool] = None
    info_only: Optional[bool] = None
    close_stop: Optional[str] = None
    open_stop: Optional[str] = None


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=40)
    password: str = Field(..., min_length=1, max_length=200)


class ResetRequest(BaseModel):
    whistle: Optional[str] = Field(None, pattern=r"^([01]?\d|2[0-3]):[0-5]\d$", description="Abpfiff, z. B. 17:20")
    speed: float = Field(1.0, ge=0.5, le=60, description="10 = 1 echte Minute entspricht 10 Spielminuten")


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


def _admin(request: Request) -> Optional[str]:
    """Nom de l'admin connecté (cookie de session), « script » pour la clé machine POLICE_KEY, sinon None.
    Sans DASHBOARD_LOGIN, tout le monde a accès aux commandes (nom « Polizei » dans le journal)."""
    user = auth.session_user(request.cookies.get(SESSION_COOKIE))
    if user:
        return user
    key = request.headers.get("x-police-key", "")
    if POLICE_KEY and key and hmac.compare_digest(key, POLICE_KEY):
        return "script"
    return None if LOGIN_REQUIRED else OPEN_USER


def _check_police(request: Request) -> str:
    user = _admin(request)
    if not user:
        raise HTTPException(401, "Bitte als Admin anmelden / please log in as admin")
    return user


# --- Anti-force brute : 5 essais ratés en 5 minutes par appareil, puis 429 ------
LOGIN_MAX_FAILS = 5
LOGIN_WINDOW_S = 300
_login_fails: dict[str, list[float]] = {}


def _is_https(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


def _public_base(request: Request) -> str:
    """Adresse publique pour les QR codes : PUBLIC_URL (par défaut le domaine ngrok), sinon les en-têtes du proxy."""
    if PUBLIC_URL:
        return PUBLIC_URL
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}"


# --- Pages -----------------------------------------------------------------
@app.get("/", include_in_schema=False)
def fan_page():
    return FileResponse(STATIC / "fan.html")


@app.get("/dashboard", include_in_schema=False)
def dashboard_page():
    return FileResponse(STATIC / "dashboard.html")


@app.get("/qr", include_in_schema=False)
def qr_page():
    return FileResponse(STATIC / "qr.html")


@app.get("/qr/{target}.png", include_in_schema=False)
def qr_png(target: str, request: Request):
    """QR code vers la page fan ou vers le tableau de bord (qui demande ensuite la connexion admin)."""
    import qrcode
    from qrcode.constants import ERROR_CORRECT_M

    base = _public_base(request)
    if target == "fan":
        url = base + "/"
    elif target == "dashboard":
        url = base + "/dashboard"
    else:
        raise HTTPException(404, "Unknown QR target")
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=12, border=2)
    qr.add_data(url)
    img = qr.make_image(fill_color="#141414", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


# --- API -------------------------------------------------------------------
@app.get("/api/qr-info")
def qr_info(request: Request):
    """Adresses encodées dans les QR codes (affichées sous les codes)."""
    base = _public_base(request)
    return {"fan": base + "/", "dashboard": base + "/dashboard"}


# --- Connexion admin ---------------------------------------------------------
@app.post("/api/login")
def login(req: LoginRequest, request: Request):
    key, now = _client_key(request), time.time()
    fails = [t for t in _login_fails.get(key, []) if now - t < LOGIN_WINDOW_S]
    if len(fails) >= LOGIN_MAX_FAILS:
        raise HTTPException(429, "Zu viele Versuche, bitte in 5 Minuten erneut / too many attempts, try again in 5 minutes")
    if not auth.authenticate(req.username, req.password):
        _login_fails[key] = fails + [now]
        raise HTTPException(401, "Benutzername oder Passwort falsch / wrong username or password")
    _login_fails.pop(key, None)
    token = auth.create_session(req.username.strip())
    resp = JSONResponse({"ok": True, "username": req.username.strip()})
    resp.set_cookie(SESSION_COOKIE, token, max_age=auth.SESSION_HOURS * 3600, httponly=True,
                    samesite="strict", secure=_is_https(request), path="/")
    return resp


@app.post("/api/logout")
def logout(request: Request):
    auth.delete_session(request.cookies.get(SESSION_COOKIE))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return resp


@app.get("/api/me")
def me(request: Request):
    user = _admin(request)
    return {"logged_in": bool(user), "username": user, "admins_exist": bool(auth.list_admins()),
            "login_required": LOGIN_REQUIRED}


@app.get("/api/stops")
def list_stops():
    return [{"id": k, **v} for k, v in STOPS.items()]


@app.get("/api/clock")
def get_clock():
    return {**clock.as_dict(), "match_id": match_id}


@app.post("/api/slot")
def get_slot(req: SlotRequest):
    _update_crowd()
    result = state.assign_slot(
        train_time=req.train_time, reduced_mobility=req.reduced_mobility, group_size=req.group_size,
        choice=req.choice, destination=req.destination, lang=req.lang, now=clock.minute_of_day(),
    )
    since = lambda m: None if m is None else (m - clock.whistle_minute) % (24 * 60)   # minute de la journée -> depuis le coup de sifflet
    with db.connect() as con:
        con.execute("INSERT INTO slots (match_id, ts, minute, status, stop_id, departure, group_size, wait_from, wait_until) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (match_id, time.time(), clock.minutes_since_whistle(), result["status"],
                     result.get("stop"), result.get("departure"), req.group_size,
                     since(result.get("wait_from")), since(result.get("wait_until"))))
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
    with db.connect() as con:
        con.execute("INSERT INTO reports (match_id, ts, minute, stop_id) VALUES (?,?,?,?)",
                    (match_id, now, clock.minutes_since_whistle(), req.stop))
    return {"ok": True, "message": "Danke! / Thanks!"}


def _store_counts(items: List[CountRequest]) -> None:
    for c in items:
        if c.stop not in STOPS:
            raise HTTPException(404, f"Unknown stop {c.stop}")
    now, minute = time.time(), clock.minutes_since_whistle()
    _crowd["external_ts"] = now   # de vrais comptages arrivent : la foule intégrée se met en pause
    for c in items:
        state.set_count(c.stop, waiting=c.waiting, boardings=c.boardings)
    with db.connect() as con:
        con.executemany("INSERT INTO counts (match_id, ts, minute, stop_id, waiting, boardings) VALUES (?,?,?,?,?,?)",
                        [(match_id, now, minute, c.stop, c.waiting, c.boardings) for c in items])


@app.post("/api/count")
def count(req: CountRequest):
    """Appelé par le boîtier KL-Notnetz (un arrêt à la fois)."""
    _store_counts([req])
    return {"ok": True}


@app.post("/api/counts")
def counts(req: CountBatch):
    """Plusieurs arrêts en une requête (simulation/fake_counts.py)."""
    _store_counts(req.counts)
    return {"ok": True, "stored": len(req.counts)}


@app.post("/api/police")
def police(req: PoliceRequest, request: Request):
    """Interrupteurs réservés à la police / la ville : connexion admin exigée."""
    user = _check_police(request)
    events = []
    if req.kantstrasse_closed is not None:
        state.kantstrasse_closed = req.kantstrasse_closed
        events.append(("kantstrasse_closed", str(req.kantstrasse_closed)))
    if req.info_only is not None:
        state.info_only = req.info_only
        events.append(("info_only", str(req.info_only)))
    if req.bus_lane is not None:
        state.bus_lane = req.bus_lane
        events.append(("bus_lane", str(req.bus_lane)))
    if req.close_stop in STOPS:
        state.closed_stops.add(req.close_stop)
        events.append(("close_stop", req.close_stop))
    if req.open_stop in STOPS:
        state.closed_stops.discard(req.open_stop)
        events.append(("open_stop", req.open_stop))
    if events:
        with db.connect() as con:
            con.executemany("INSERT INTO police_events (match_id, ts, minute, action, value, admin) "
                            "VALUES (?,?,?,?,?,?)",
                            [(match_id, time.time(), clock.minutes_since_whistle(), a, v, user) for a, v in events])
    return state.dashboard()["police"]


@app.get("/api/dashboard")
def dashboard():
    _update_crowd()
    return {**state.dashboard(clock.minute_of_day()), "clock": clock.as_dict(),
            "crowd_source": "model" if DEMO_CROWD and time.time() - _crowd["external_ts"] >= EXTERNAL_TIMEOUT_S else "counts"}


@app.get("/api/history")
def history():
    """Courbes pour les graphiques : direct (par arrêt), référence SANS et prévision AVEC Betze-Takt, créneaux."""
    _update_crowd()
    return {**db.history(match_id, now_minute=clock.minutes_since_whistle()), "clock": clock.as_dict()}


@app.post("/api/reset")
def reset(request: Request, req: Optional[ResetRequest] = None):
    """Remet la démo à zéro et démarre un nouveau match (horloge de démo)."""
    global state, clock, match_id
    _check_police(request)
    req = req or ResetRequest()
    clock = Clock(req.whistle, req.speed)
    state = State()
    _last_report.clear()
    _crowd.update(mix=0.0, mix_ts=time.time(), last_saved=-1)
    match_id = db.new_live_match(time.time(), clock.whistle_clock)
    return {"ok": True, "match_id": match_id, "clock": clock.as_dict()}
