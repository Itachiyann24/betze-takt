"""Envoie des comptages réalistes aux 10 arrêts pour animer le tableau de bord pendant la démo.

    python simulation/fake_counts.py                          # vers http://localhost:8000, horloge actuelle
    python simulation/fake_counts.py --reset --speed 10       # nouveau match, 1 min réelle = 10 min de match
    python simulation/fake_counts.py https://xxxx.ngrok-free.app --reset --speed 10

Les valeurs suivent la courbe « AVEC Betze-Takt » de simulation/crowd.py, à la minute donnée par
l'horloge de démo de l'API (GET /api/clock). Le boîtier KL-Notnetz enverra plus tard les mêmes requêtes.
Si la police active la « voie réservée aux navettes » sur le tableau de bord, les comptages glissent
en ~20 s vers la courbe « avec voie réservée » : les files fondent.
--reset demande POLICE_KEY dans .env (clé machine) ; sinon, « Neustart » dans le tableau de bord (admin connecté).
"""
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))   # pour « python simulation/fake_counts.py » depuis la racine

from simulation.crowd import MINUTES, simulate  # noqa: E402

BASE, SPEED, RESET = "http://localhost:8000", 10.0, False
_argv = iter(sys.argv[1:])
for _a in _argv:
    if _a == "--speed":
        SPEED = float(next(_argv))
    elif _a == "--reset":
        RESET = True
    else:
        BASE = _a.rstrip("/")


def police_key() -> str:
    key = os.environ.get("POLICE_KEY", "")
    env = ROOT / ".env"
    if not key and env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("POLICE_KEY="):
                key = line.split("=", 1)[1].strip()
    return key


def call(path, data=None):
    headers = {"Content-Type": "application/json", "ngrok-skip-browser-warning": "1"}
    if police_key():
        headers["X-Police-Key"] = police_key()
    req = urllib.request.Request(BASE + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read() or b"{}")


def main():
    if RESET:
        try:
            c = call("/api/reset", {"speed": SPEED})["clock"]
            print(f"Neues Spiel: Abpfiff {c['whistle']}, Tempo x{c['speed']}")
        except urllib.error.HTTPError as e:
            if e.code != 401:
                raise
            print("--reset abgelehnt: POLICE_KEY in .env eintragen, oder im Dashboard angemeldet auf « Neustart » klicken.")
            return
    sim = simulate(with_betze=True, seed=None)
    sim_lane = simulate(with_betze=True, seed=None, bus_lane=True)
    lane = 0.0   # 0 = bus dans les bouchons, 1 = voie réservée active (effet progressif)
    print(f"Sende Zählungen an {BASE} (Strg+C zum Beenden)")
    while True:
        try:
            c = call("/api/clock")
        except OSError as e:   # API neu gestartet oder WLAN weg: warten statt abstürzen
            print(f"API nicht erreichbar ({e.__class__.__name__}), neuer Versuch in 3 s …")
            time.sleep(3)
            continue
        minute = c["minute"]
        if minute >= MINUTES:
            print("Simulation beendet (2 h 30 nach Abpfiff).")
            return
        try:
            target = 1.0 if call("/api/dashboard")["police"].get("bus_lane") else 0.0
        except OSError:
            target = lane
        lane += (target - lane) * 0.3
        i = int(minute)
        frac = minute - i
        j = min(i + 1, MINUTES - 1)
        batch = []
        for sid, v in sim["stops"].items():
            vl = sim_lane["stops"][sid]
            w_jam = v["waiting"][i] * (1 - frac) + v["waiting"][j] * frac
            w_lane = vl["waiting"][i] * (1 - frac) + vl["waiting"][j] * frac
            w = w_jam * (1 - lane) + w_lane * lane
            w = max(0, round(w * random.uniform(0.95, 1.05)))
            batch.append({"stop": sid, "waiting": w, "boardings": v["boardings"][i]})
        try:
            call("/api/counts", {"counts": batch})
        except OSError:
            continue
        total = sum(b["waiting"] for b in batch)
        print(f"{c['clock']}  Minute {minute:6.1f}  Wartende gesamt {total:5d}  "
              + " ".join(f"{b['stop']}:{b['waiting']}" for b in batch) + ("  [Busspur]" if target else ""))
        time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nBeendet.")
