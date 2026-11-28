"""Génère les QR codes de la page fan et du tableau de bord police.

    python tools/make_qr.py https://xxxx.ngrok-free.app

Produit tools/qr-fans.png et tools/qr-polizei.png (avec la clé POLICE_KEY de .env si elle existe).
Plus simple pendant la démo : ouvrir https://xxxx.ngrok-free.app/qr dans le navigateur.
"""
import sys
from pathlib import Path

import qrcode

ROOT = Path(__file__).resolve().parent.parent
url = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")

key = ""
env = ROOT / ".env"
if env.is_file():
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("POLICE_KEY="):
            key = line.split("=", 1)[1].strip()

out = Path(__file__).resolve().parent
targets = {"qr-fans.png": url + "/", "qr-polizei.png": url + "/dashboard" + (f"#key={key}" if key else "")}
for name, target in targets.items():
    qrcode.make(target).save(out / name)
    shown = target.replace(key, "•••") if key else target
    print(f"{name}: {shown}")
if key:
    print("Achtung: qr-polizei.png enthält den Polizei-Schlüssel – nicht öffentlich zeigen.")
