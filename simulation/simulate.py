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
# Voie réservée aux navettes (décision police / ville) : les navettes évitent les bouchons
SIM_MINUTES = 240
SEED = 42
# ---------------------------------------------------------------------------

OUT = Path(__file__).resolve().parent


def arrivals(n, start=0, mean=MEAN_LEAVE, rng=None):
    """Minutes d'arrivée à l'arrêt (loi exponentielle autour du coup de sifflet)."""
    return np.floor(start + rng.exponential(mean, n)).astype(int)


def simulate(betze_takt: bool, rng, share_stay: float = SHARE_STAY, bus_lane: bool = False):
    n = FANS_SHUTTLE
    if betze_takt:
        n_walk = int(n * SHARE_WALK)
        n_stay = int(n * share_stay)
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
    waits, prio_waits, queue_len = [], [], np.zeros(SIM_MINUTES)
    bus_free_at = np.zeros(FLEET)
    stuck_minutes = 0.0
    i = 0
    for t in range(SIM_MINUTES):
        while i < len(pending) and pending[i][0] <= t:
            queue.append(pending[i]); i += 1
        # congestion sur les 15 dernières minutes
        recent = departing[max(0, t - 14): t + 1].sum()
        congestion = 0.0 if bus_lane else CONGESTION_FACTOR * min(1.0, recent / PEAK_REF)
        rt = BASE_ROUND_TRIP * (1 + congestion)
        for b in range(FLEET):
            if bus_free_at[b] <= t and queue:
                queue.sort(key=lambda x: (not x[1], x[0]))
                boarding, queue = queue[:SEATS], queue[SEATS:]
                waits += [t - a for a, _ in boarding]
                prio_waits += [t - a for a, p in boarding if p]
                bus_free_at[b] = t + rt
                stuck_minutes += rt - BASE_ROUND_TRIP
        queue_len[t] = len(queue)
    waits = np.array(waits)
    return {
        "waits": waits, "queue": queue_len, "walk": n_walk,
        "prio_avg": float(np.mean(prio_waits)) if prio_waits else None,
        "avg": waits.mean(), "p90": np.percentile(waits, 90), "max": waits.max(),
        "over30": (waits > 30).mean() * 100, "stuck": stuck_minutes,
        "last": int(np.nonzero(queue_len)[0].max()) if queue_len.any() else 0,
    }


def write_summary(base, bt, robust, lane):
    """Écrit simulation/resultats.md : chiffres clés à reprendre sur les diapositives."""
    gain = (1 - bt["avg"] / base["avg"]) * 100
    lines = [
        "# Résultats de la simulation (hypothèses, pas des mesures)",
        "",
        "> **Ancien modèle simplifié (6 000 fans, 3 arrêts).** Les chiffres de la présentation viennent de",
        "> `python -m simulation.crowd` (10 arrêts, ~11 000 fans en bus) : 32 → 20 min d'attente moyenne,",
        "> ~7 min avec la voie réservée. Les conclusions et les limites ci-dessous restent valables.",
        "",
        "Généré par `python3 simulation/simulate.py`.",
        "",
        "| Indicateur | Sans Betze-Takt | Avec Betze-Takt | Avec + voie réservée |",
        "|---|---|---|---|",
        f"| Attente moyenne à l'arrêt | {base['avg']:.0f} min | {bt['avg']:.0f} min (−{gain:.0f} %) "
        f"| {lane['avg']:.0f} min (−{(1 - lane['avg'] / base['avg']) * 100:.0f} %) |",
        f"| 90 % des fans attendent moins de | {base['p90']:.0f} min | {bt['p90']:.0f} min | {lane['p90']:.0f} min |",
        f"| Attente maximale | {base['max']:.0f} min | {bt['max']:.0f} min | {lane['max']:.0f} min |",
        f"| Fans qui attendent plus de 30 min | {base['over30']:.0f} % | {bt['over30']:.0f} % | {lane['over30']:.0f} % |",
        f"| Attente des prioritaires (train, mobilité réduite) | {base['avg']:.0f} min | {bt['prio_avg']:.0f} min "
        f"| {lane['prio_avg']:.0f} min |",
        f"| File vidée après | {base['last']} min | {bt['last']} min | {lane['last']} min |",
        f"| Places libérées (fans à pied) | 0 | {bt['walk']} | {lane['walk']} |",
        "",
        "## Robustesse : et si moins de fans prennent le Bleib-Bonus ?",
        "",
        "| Bleib-Bonus | Attente moyenne | Plus de 30 min |",
        "|---|---|---|",
        f"| Sans Betze-Takt | {base['avg']:.0f} min | {base['over30']:.0f} % |",
    ]
    lines += [f"| {share:.0%} | {r['avg']:.0f} min | {r['over30']:.0f} % |" for share, r in robust]
    lines += [
        "",
        "## Hypothèses principales",
        "",
        f"1. {FANS_SHUTTLE} fans rentrent en navette, avec {FLEET} navettes de {SEATS} places.",
        f"2. Aller-retour de {BASE_ROUND_TRIP} min sans bouchon, jusqu'à +{CONGESTION_FACTOR:.0%} au pic de circulation.",
        f"3. Avec Betze-Takt : {SHARE_WALK:.0%} descendent à pied, {SHARE_STAY:.0%} prennent le Bleib-Bonus "
        f"(départ 30 à 45 min plus tard), {SHARE_PRIORITY:.0%} sont prioritaires.",
        f"4. Les fans arrivent à l'arrêt en moyenne {MEAN_LEAVE} min après le coup de sifflet ; "
        f"{OTHER_TRAFFIC} autres spectateurs partent en même temps (voiture, à pied).",
        "",
        "L'attente est mesurée à l'arrêt : les 30 min du Bleib-Bonus passées au stade ne sont pas comptées.",
        "",
        "## Ce que la simulation montre, et ce qu'elle ne montre pas",
        "",
        "- Betze-Takt seul ne réduit pas les bouchons : les autres spectateurs (voitures) saturent la route ",
        "  à eux seuls. Le gain vient de l'étalement des départs et de la priorité, pas de moins de voitures.",
        "- La voie réservée aux navettes (décision police / ville, bouton du tableau de bord) est le levier ",
        "  le plus fort : les navettes gardent un aller-retour de 20 min au lieu de 50 au pic.",
        "- Le Bleib-Bonus est l'hypothèse la plus fragile (voir le tableau de robustesse).",
        "",
    ]
    (OUT / "resultats.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    base = simulate(False, np.random.default_rng(SEED))
    bt = simulate(True, np.random.default_rng(SEED))
    lane = simulate(True, np.random.default_rng(SEED), bus_lane=True)

    print("                              Sans      Avec Betze-Takt   + voie réservée")
    print(f"Attente moyenne (min)       {base['avg']:6.1f}    {bt['avg']:6.1f}            {lane['avg']:6.1f}")
    print(f"90 % attendent moins de     {base['p90']:6.0f}    {bt['p90']:6.0f}            {lane['p90']:6.0f}  min")
    print(f"Attente maximale (min)      {base['max']:6.0f}    {bt['max']:6.0f}            {lane['max']:6.0f}")
    print(f"Part attendant > 30 min     {base['over30']:5.0f} %   {bt['over30']:5.0f} %           {lane['over30']:5.0f} %")
    print(f"File vidée après (min)      {base['last']:6d}    {bt['last']:6d}            {lane['last']:6d}")
    print(f"Fans à pied (places libérées)          {bt['walk']}")
    print(f"Attente des prioritaires    {base['avg']:6.1f}    {bt['prio_avg']:6.1f}  (train, mobilité réduite)")

    # Test de robustesse : moins de fans acceptent le Bleib-Bonus
    print("\nRobustesse (part de Bleib-Bonus) :   attente moy.   > 30 min")
    print(f"  sans Betze-Takt                    {base['avg']:6.1f}      {base['over30']:4.0f} %")
    robust = []
    for share in (0.30, 0.15, 0.0):
        r = simulate(True, np.random.default_rng(SEED), share_stay=share)
        robust.append((share, r))
        print(f"  avec, Bleib-Bonus {share:4.0%}             {r['avg']:6.1f}      {r['over30']:4.0f} %")
    print("\n⚠️  Résultats issus d'hypothèses (voir le haut du fichier), pas de mesures réelles.")
    write_summary(base, bt, robust, lane)

    t = np.arange(SIM_MINUTES)
    plt.figure(figsize=(10, 5))
    plt.plot(t, base["queue"], label="Sans Betze-Takt", color="#8A8F99", lw=2.5)
    plt.plot(t, bt["queue"], label="Avec Betze-Takt", color="#D64933", lw=2.5)
    plt.plot(t, lane["queue"], label="Avec Betze-Takt + voie réservée", color="#2E7D32", lw=2.5, ls="--")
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
    print(f"Chiffres pour les diapositives : {OUT / 'resultats.md'}")


if __name__ == "__main__":
    main()
