"""Crée la base SQLite et enregistre les courbes simulées SANS / AVEC Betze-Takt.

    python -m db.seed            # crée ou complète betze_takt.db
    python -m db.seed --force    # recalcule les courbes simulées

L'API le fait aussi toute seule au démarrage si la base est vide.
"""
import sys

from backend import db

if __name__ == "__main__":
    db.init()
    db.seed_simulations(force="--force" in sys.argv)
    with db.connect() as con:
        for row in con.execute("SELECT label, peak_waiting, peak_minute FROM v_match_summary"):
            print(f"{row['label']:45s} Spitze {row['peak_waiting'] or 0:5d} Wartende (Minute {row['peak_minute']})")
        print("Haltestellen:", con.execute("SELECT COUNT(*) FROM stops").fetchone()[0])
    print(f"OK -> {db.DEFAULT_DB}")
