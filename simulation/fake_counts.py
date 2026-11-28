"""Envoie de faux comptages à l'API pour animer le tableau de bord pendant la démo.

    python3 simulation/fake_counts.py                 # vers http://localhost:8000
    python3 simulation/fake_counts.py https://xxxx.ngrok-free.app

Scénario : la foule arrive, l'arrêt B déborde vers 40 s (alerte + recommandation),
puis tout redescend. Si la police active la « voie réservée aux navettes » sur le
tableau de bord, les navettes reviennent plus vite et les files fondent en ~15 s.
Le boîtier KL-Notnetz enverra plus tard les mêmes requêtes.
"""
import json
import math
import random
import sys
import time
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")


def post(path, data):
    req = urllib.request.Request(BASE + path, data=json.dumps(data).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.read()


def bus_lane_active() -> bool:
    try:
        with urllib.request.urlopen(BASE + "/api/dashboard", timeout=5) as r:
            return bool(json.load(r)["police"].get("bus_lane"))
    except (OSError, ValueError, KeyError):
        return False


def main():
    print(f"Envoi de comptages vers {BASE} (Ctrl+C pour arrêter)")
    t = 0
    lane = 1.0   # 1 = navettes dans les bouchons ; descend vers 0.4 avec la voie réservée
    while True:
        rise = min(1.0, t / 30)                       # montée sur 30 s
        fall = max(0.0, 1 - max(0, t - 90) / 60)      # descente après 90 s
        target = 0.4 if bus_lane_active() else 1.0
        lane += (target - lane) * 0.25               # effet progressif (~15 s)
        level = rise * fall * lane
        spike = 1.0 + (1.2 if 35 <= t <= 80 else 0.0)  # pic sur l'arrêt B
        counts = {
            "A": int(300 * level + random.randint(-15, 15)),
            "B": int(280 * level * spike + random.randint(-15, 15)),
            "C": int(150 * level + random.randint(-10, 10)),
        }
        for stop, waiting in counts.items():
            post("/api/count", {"stop": stop, "waiting": max(0, waiting), "boardings": random.randint(0, 20)})
        print(f"t={t:3d}s  " + "  ".join(f"{k}:{max(0, v):4d}" for k, v in counts.items())
              + ("  [voie réservée]" if target < 1 else ""))
        time.sleep(3)
        t += 3
        if t > 160:
            t = 0   # on recommence le scénario


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nArrêt.")
