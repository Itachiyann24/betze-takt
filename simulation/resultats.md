# Résultats de la simulation (hypothèses, pas des mesures)

Généré par `python3 simulation/simulate.py`.

| Indicateur | Sans Betze-Takt | Avec Betze-Takt |
|---|---|---|
| Attente moyenne à l'arrêt | 33 min | 22 min (−34 %) |
| 90 % des fans attendent moins de | 61 min | 35 min |
| Attente maximale | 65 min | 43 min |
| Fans qui attendent plus de 30 min | 57 % | 37 % |
| Attente des prioritaires (train, mobilité réduite) | 33 min | 9 min |
| Places libérées (fans à pied) | 0 | 600 |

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
