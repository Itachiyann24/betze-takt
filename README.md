# Betze-Takt ⚽

**42-Hackathon Kaiserslautern · Track 3 · 28.11.2026**
Équipe : Yann Lemogoun, Yvan

> Après un match au Betze, tout le monde part en même temps et attend des heures sa navette.
> **Betze-Takt étale les départs** : ceux qui ont un train ou une mobilité réduite passent en premier,
> les autres partent maintenant, restent 30 min avec le **Bleib-Bonus**, ou descendent à pied.
> **Mêmes navettes, un tiers d'attente en moins, et les prioritaires partent en 9 min au lieu de 33.**
> Avec une voie réservée aux navettes (décision police / ville), l'attente tombe à 10 min.

- 📋 Tâches : onglet **Issues** de ce dépôt
- 🖥️ Présentation : https://claude.ai/artifact/SJHTp4jrjd2Xipdre6sPbv

## Démarrage rapide

```bash
pip install -r requirements.txt
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

| Adresse | Contenu |
|---|---|
| http://localhost:8000/ | Page fan (téléphone) |
| http://localhost:8000/dashboard | Tableau de bord police / ville / SWK |
| http://localhost:8000/docs | Documentation interactive de l'API |

### Pour la démo devant le jury

```bash
# Terminal 1 : l'API
uvicorn backend.main:app --host 0.0.0.0 --port 8000
# Terminal 2 : URL publique (ne plus fermer ensuite !)
ngrok http 8000
# Terminal 3 : faux comptages pour animer le tableau de bord
python3 simulation/fake_counts.py
# QR code avec l'URL ngrok
python3 tools/make_qr.py https://xxxx.ngrok-free.app
```

Remettre la démo à zéro : `curl -X POST http://localhost:8000/api/reset`

### Scénario de démo (environ 3 min)

Avant le pitch : API + ngrok lancés, `curl -X POST …/api/reset`, `/dashboard` ouvert sur l'ordinateur
projeté, QR code affiché. **Ne lancer `fake_counts.py` qu'au moment indiqué** (le pic arrive 40 s après).

| Moment | Qui | Action | Ce que le jury voit |
|---|---|---|---|
| 0:00 | Yann | Le problème : 6 000 fans partent en même temps, jusqu'à 65 min d'attente | Diapositive |
| 0:30 | Yvan | Montre le QR code : le jury scanne avec son téléphone | Page fan |
| 0:45 | Yvan | Sur son téléphone : train à 17:45 → créneau prioritaire | « Du erreichst deinen Zug » |
| 1:00 | Yann | Lance `python3 simulation/fake_counts.py https://xxxx.ngrok-free.app` | Les files montent |
| 1:15 | Yann | Explique les 3 choix : partir maintenant, Bleib-Bonus, à pied | Page fan |
| 1:40 | Yann | L'arrêt B passe au **rouge** | Alerte + 3 recommandations |
| 1:55 | Yann | Clique **Voie réservée aux navettes** (rôle de la police) | Bouton « Oui » |
| 2:10 | Yann | Les files fondent, B repasse à l'orange, les recommandations disparaissent | Tableau de bord |
| 2:30 | Yann | Chiffres de la simulation (`simulation/resultats.md`) + **limites** | Diapositive |

Phrases clés : « mêmes navettes, un tiers d'attente en moins » ; « l'application ne règle pas les voitures,
elle donne à la police les chiffres pour ouvrir la voie réservée » ; « ce sont des hypothèses, pas des mesures ».

Si quelque chose casse : `curl -X POST …/api/reset`, relancer `fake_counts.py`, et montrer les graphiques.

## Structure

```
backend/scheduler.py    Logique : créneaux, priorités, état des arrêts (sans dépendance, testable seule)
backend/main.py         API FastAPI + journal SQLite (aucune donnée personnelle)
static/fan.html         Page fan : DE/EN, train, mobilité réduite, groupe, 3 choix, « Arrêt bondé »
static/dashboard.html   Tableau de bord : arrêts, alertes, recommandations, commandes police
simulation/simulate.py  Simulation avant / après (courbes pour la présentation)
simulation/fake_counts.py  Faux comptages pour la démo
tools/make_qr.py        QR code de la page fan
```

## API

| Méthode | Chemin | Rôle |
|---|---|---|
| POST | `/api/slot` | `train_time` (HH:MM ou vide), `reduced_mobility`, `group_size`, `choice` (now/stay/walk), `destination`, `lang` → navette, arrêt, heure, bonus |
| POST | `/api/report` | Bouton « Arrêt bondé » (`stop`), limité à 1 toutes les 2 min par appareil |
| POST | `/api/count` | Comptage par arrêt (`stop`, `waiting`, `boardings`) — simulation ou boîtier KL-Notnetz |
| POST | `/api/police` | `kantstrasse_closed`, `bus_lane`, `info_only`, `close_stop`, `open_stop` |
| GET | `/api/dashboard` | Arrêts, files, recommandations, indicateurs |
| POST | `/api/reset` | Remise à zéro de la démo |

## Ordre de priorité

1. **Train** → navette vers la gare qui arrive au moins 10 min avant le train
2. **Mobilité réduite** → navette accessible, places réservées (25 % de chaque navette)
3. **Groupes / fan-clubs** → un créneau pour tout le groupe
4. **Les autres** → l'arrêt le moins chargé ; Bleib-Bonus = départ 30 min plus tard

La police garde la main : fermer un arrêt, Kantstraße fermée (détour), voie réservée aux navettes
(les navettes évitent les bouchons : −10 min par trajet), mode information seulement.

## Nos hypothèses (simulation)

Toutes en haut de `simulation/simulate.py` : 6 000 fans en navette, 20 navettes de 80 places,
aller-retour de 20 min sans bouchon (jusqu'à +150 % au pic), 10 % à pied et 30 % de Bleib-Bonus
avec Betze-Takt. **Ce sont des hypothèses de démonstration, pas des mesures** : à dire au jury.
Résultats, test de robustesse et limites : `simulation/resultats.md`. Betze-Takt seul ne réduit pas
les bouchons (les voitures saturent la route) ; le gain vient de l'étalement des départs et de la priorité.
