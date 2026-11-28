"""Génère le QR code de la page fan.

    python3 tools/make_qr.py https://xxxx.ngrok-free.app

Produit tools/qr.png à mettre sur la diapositive de démo.
"""
import sys
from pathlib import Path

import qrcode

url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
out = Path(__file__).resolve().parent / "qr.png"
qrcode.make(url).save(out)
print(f"QR code pour {url} → {out}")
