# Résultats de la simulation (hypothèses, pas des mesures)

> **Ancien modèle simplifié (6 000 fans, 3 arrêts).** Les chiffres de la présentation viennent de
> `python -m simulation.crowd` (10 arrêts, ~11 000 fans en bus) : 32 → 20 min d'attente moyenne,
> ~7 min avec la voie réservée. Les conclusions et les limites ci-dessous restent valables.

Généré par `python3 simulation/simulate.py`.

| Indicateur | Sans Betze-Takt | Avec Betze-Takt | Avec + voie réservée |
|---|---|---|---|
| Attente moyenne à l'arrêt | 33 min | 22 min (−34 %) | 10 min (−69 %) |
| 90 % des fans attendent moins de | 61 min | 35 min | 20 min |
| Attente maximale | 65 min | 43 min | 30 min |
| Fans qui attendent plus de 30 min | 57 % | 37 % | 0 % |
| Attente des prioritaires (train, mobilité réduite) | 33 min | 9 min | 6 min |
| File vidée après | 78 min | 78 min | 60 min |
| Places libérées (fans à pied) | 0 | 600 | 600 |

## Robustesse : et si moins de fans prennent le Bleib-Bonus ?

| Bleib-Bonus | Attente moyenne | Plus de 30 min |
|---|---|---|
| Sans Betze-Takt | 33 min | 57 % |
| 30% | 22 min | 37 % |
| 15% | 26 min | 57 % |
| 0% | 30 min | 55 % |

## Hypothèses principales

1. 6000 fans rentrent en navette, avec 20 navettes de 80 places.
2. Aller-retour de 20 min sans bouchon, jusqu'à +150% au pic de circulation.
3. Avec Betze-Takt : 10% descendent à pied, 30% prennent le Bleib-Bonus (départ 30 à 45 min plus tard), 10% sont prioritaires.
4. Les fans arrivent à l'arrêt en moyenne 6 min après le coup de sifflet ; 15000 autres spectateurs partent en même temps (voiture, à pied).

L'attente est mesurée à l'arrêt : les 30 min du Bleib-Bonus passées au stade ne sont pas comptées.

## Ce que la simulation montre, et ce qu'elle ne montre pas

- Betze-Takt seul ne réduit pas les bouchons : les autres spectateurs (voitures) saturent la route 
  à eux seuls. Le gain vient de l'étalement des départs et de la priorité, pas de moins de voitures.
- La voie réservée aux navettes (décision police / ville, bouton du tableau de bord) est le levier 
  le plus fort : les navettes gardent un aller-retour de 20 min au lieu de 50 au pic.
- Le Bleib-Bonus est l'hypothèse la plus fragile (voir le tableau de robustesse).
