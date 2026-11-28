"""Simulation simple : attente des navettes après un match, SANS et AVEC Betze-Takt.

    python3 simulation/simulate.py

Produit simulation/attente.png et simulation/file.png et affiche les chiffres clés.

⚠️ Ce sont des HYPOTHÈSES de démonstration, pas des données mesurées.
Elles sont toutes ici, en haut du fichier, pour pouvoir les montrer au jury
(diapositive « Nos hypothèses ») et les changer facilement.
"""
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# ---------------------------------------------------------------- HYPOTHÈSES
FANS_SHUTTLE = 6000        # fans qui rentrent en navette P+R (hypothèse, à vérifier)
FLEET = 20                 # navettes disponibles
SEATS = 80                 # places par navette
BASE_ROUND_TRIP = 20       # aller-retour en minutes sans bouchon
CONGESTION_FACTOR = 1.5    # +150 % de temps d'aller-retour au pic de circulation
OTHER_TRAFFIC = 15000      # autres spectateurs qui partent en voiture ou à pied (même rythme)
PEAK_REF = 12000           # départs sur 15 min qui saturent la Kantstraße
MEAN_LEAVE = 6             # minutes : délai moyen de départ après le coup de sifflet

# Betze-Takt
SHARE_WALK = 0.10          # part des fans qui choisissent de descendre à pied
SHARE_STAY = 0.30          # part des fans qui prennent le Bleib-Bonus (départ 30 à 45 min plus tard)
SHARE_PRIORITY = 0.10      # train ou mobilité réduite : servis en premier
SIM_MINUTES = 240
SEED = 42
# ---------------------------------------------------------------------------

OUT = Path(__file__).resolve().parent


def arrivals(n, start=0, mean=MEAN_LEAVE, rng=None):
    """Minutes d'arrivée à l'arrêt (loi exponentielle autour du coup de sifflet)."""
    return np.floor(start + rng.exponential(mean, n)).astype(int)


def simulate(betze_takt: bool, rng):
    n = FANS_SHUTTLE
    if betze_takt:
        n_walk = int(n * SHARE_WALK)
        n_stay = int(n * SHARE_STAY)
        n_now = n - n_walk - n_stay
        arr = np.concatenate([arrivals(n_now, 0, rng=rng),
                              rng.integers(30, 46, n_stay)])
        prio = np.zeros(len(arr), bool)
        prio[rng.choice(n_now, int(n * SHARE_PRIORITY), replace=False)] = True
    else:
        n_walk = 0
        arr = arrivals(n, 0, rng=rng)
        prio = np.zeros(len(arr), bool)

    # Trafic des autres spectateurs (identique dans les deux scénarios)
    other = np.bincount(arrivals(OTHER_TRAFFIC, 0, rng=rng), minlength=SIM_MINUTES)[:SIM_MINUTES]
    fans_per_min = np.bincount(np.clip(arr, 0, SIM_MINUTES - 1), minlength=SIM_MINUTES)
    # À pied : ils partent quand même, mais pas en navette ni en voiture
    departing = other + fans_per_min

    queue = []                                # (minute d'arrivée, prioritaire)
    pending = sorted(zip(arr, prio), key=lambda x: x[0])
    waits, queue_len = [], np.zeros(SIM_MINUTES)
    bus_free_at = np.zeros(FLEET)
    stuck_minutes = 0.0
    i = 0
    for t in range(SIM_MINUTES):
        while i < len(pending) and pending[i][0] <= t:
            queue.append(pending[i]); i += 1
        # congestion sur les 15 dernières minutes
        recent = departing[max(0, t - 14): t + 1].sum()
        rt = BASE_ROUND_TRIP * (1 + CONGESTION_FACTOR * min(1.0, recent / PEAK_REF))
        for b in range(FLEET):
            if bus_free_at[b] <= t and queue:
                queue.sort(key=lambda x: (not x[1], x[0]))
                boarding, queue = queue[:SEATS], queue[SEATS:]
                waits += [t - a for a, _ in boarding]
                bus_free_at[b] = t + rt
                stuck_minutes += rt - BASE_ROUND_TRIP
        queue_len[t] = len(queue)
    waits = np.array(waits)
    return {
        "waits": waits, "queue": queue_len, "walk": n_walk,
        "avg": waits.mean(), "p90": np.percentile(waits, 90), "max": waits.max(),
        "over30": (waits > 30).mean() * 100, "stuck": stuck_minutes,
        "last": int(np.nonzero(queue_len)[0].max()) if queue_len.any() else 0,
    }


def main():
    base = simulate(False, np.random.default_rng(SEED))
    bt = simulate(True, np.random.default_rng(SEED))

    print("                              Sans      Avec Betze-Takt")
    print(f"Attente moyenne (min)       {base['avg']:6.1f}    {bt['avg']:6.1f}")
    print(f"90 % attendent moins de     {base['p90']:6.0f}    {bt['p90']:6.0f}  min")
    print(f"Attente maximale (min)      {base['max']:6.0f}    {bt['max']:6.0f}")
    print(f"Part attendant > 30 min     {base['over30']:5.0f} %   {bt['over30']:5.0f} %")
    print(f"File vidée après (min)      {base['last']:6d}    {bt['last']:6d}")
    print(f"Fans à pied (places libérées)          {bt['walk']}")
    print("\n⚠️  Résultats issus d'hypothèses (voir le haut du fichier), pas de mesures réelles.")

    t = np.arange(SIM_MINUTES)
    plt.figure(figsize=(10, 5))
    plt.plot(t, base["queue"], label="Sans Betze-Takt", color="#8A8F99", lw=2.5)
    plt.plot(t, bt["queue"], label="Avec Betze-Takt", color="#D64933", lw=2.5)
    plt.xlabel("Minutes après le coup de sifflet final")
    plt.ylabel("Fans qui attendent une navette")
    plt.title("Taille de la file d'attente aux arrêts (simulation)")
    plt.xlim(0, max(base["last"], bt["last"]) + 10)
    plt.legend(); plt.grid(alpha=.3); plt.tight_layout()
    plt.savefig(OUT / "file.png", dpi=150)

    plt.figure(figsize=(10, 5))
    bins = np.arange(0, max(base["max"], bt["max"]) + 5, 5)
    plt.hist(base["waits"], bins=bins, alpha=.6, label="Sans Betze-Takt", color="#8A8F99")
    plt.hist(bt["waits"], bins=bins, alpha=.7, label="Avec Betze-Takt", color="#D64933")
    plt.xlabel("Attente à l'arrêt (minutes)")
    plt.ylabel("Nombre de fans")
    plt.title("Répartition des temps d'attente (simulation)")
    plt.legend(); plt.grid(alpha=.3); plt.tight_layout()
    plt.savefig(OUT / "attente.png", dpi=150)
    print(f"\nGraphiques : {OUT / 'file.png'} et {OUT / 'attente.png'}")


if __name__ == "__main__":
    main()
