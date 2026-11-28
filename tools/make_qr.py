"""Génère les QR codes de la page fan et du tableau de bord police.

    python tools/make_qr.py                                  # adresse fixe ngrok (par défaut)
    python tools/make_qr.py https://autre-adresse.example    # autre adresse

Produit tools/qr-fans.png et tools/qr-polizei.png.
Le QR police mène seulement à la page de connexion : il ne contient aucun mot de passe.
"""
import sys
from pathlib import Path

import qrcode

DEFAULT_URL = "https://overshoot-saline-debtor.ngrok-free.dev"
url = (sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL).rstrip("/")

out = Path(__file__).resolve().parent
for name, target in {"qr-fans.png": url + "/", "qr-polizei.png": url + "/dashboard"}.items():
    qrcode.make(target).save(out / name)
    print(f"{name}: {target}")
