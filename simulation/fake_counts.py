"""Envoie de faux comptages à l'API pour animer le tableau de bord pendant la démo.

    python3 simulation/fake_counts.py                 # vers http://localhost:8000
    python3 simulation/fake_counts.py https://xxxx.ngrok-free.app

Scénario : la foule arrive, l'arrêt B déborde vers 40 s (alerte + recommandation),
puis tout redescend. Le boîtier KL-Notnetz enverra plus tard les mêmes requêtes.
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


def main():
    print(f"Envoi de comptages vers {BASE} (Ctrl+C pour arrêter)")
    t = 0
    while True:
        rise = min(1.0, t / 30)                       # montée sur 30 s
        fall = max(0.0, 1 - max(0, t - 90) / 60)      # descente après 90 s
        level = rise * fall
        spike = 1.0 + (1.2 if 35 <= t <= 80 else 0.0)  # pic sur l'arrêt B
        counts = {
            "A": int(300 * level + random.randint(-15, 15)),
            "B": int(280 * level * spike + random.randint(-15, 15)),
            "C": int(150 * level + random.randint(-10, 10)),
        }
        for stop, waiting in counts.items():
            post("/api/count", {"stop": stop, "waiting": max(0, waiting), "boardings": random.randint(0, 20)})
        print(f"t={t:3d}s  " + "  ".join(f"{k}:{max(0, v):4d}" for k, v in counts.items()))
        time.sleep(3)
        t += 3
        if t > 160:
            t = 0   # on recommence le scénario


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nArrêt.")
