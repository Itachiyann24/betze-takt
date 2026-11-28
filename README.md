# Betze-Takt ⚽

**42-Hackathon Kaiserslautern · Track 3 · 28.11.2026**
Équipe : Yann Lemogoun, Yvan

> Après un match au Betze, tout le monde part en même temps et attend des heures sa navette.
> **Betze-Takt étale les départs** : ceux qui ont un train ou une mobilité réduite passent en premier,
> les autres partent maintenant, restent 30 min avec le **Bleib-Bonus**, ou descendent à pied.
> **Mêmes bus, moins de bouchons, tout le monde rentre plus vite.**

- 📋 Tâches : onglet **Issues** de ce dépôt
- 🖥️ Présentation : https://claude.ai/artifact/SJHTp4jrjd2Xipdre6sPbv

## Démarrage rapide

```bash
pip install -r requirements.txt
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```
La base SQLite `betze_takt.db` est créée et remplie toute seule au démarrage (schéma : `db/schema.sql`).

| Adresse | Contenu |
|---|---|
| http://localhost:8000/ | Page fan (téléphone) : animations au scroll et au curseur, carte live des 10 arrêts, créneau |
| http://localhost:8000/dashboard | Lagebild police / ville / SWK : graphiques dans le temps, 10 arrêts, commandes |
| http://localhost:8000/qr | QR codes à projeter ou imprimer (fans = public, police = avec clé) |
| http://localhost:8000/docs | Documentation interactive de l'API |

### Pour la démo devant le jury

```bash
# .env : POLICE_KEY=<un mot de passe>  (protège les commandes police et le QR police)
# Terminal 1 : l'API
uvicorn backend.main:app --host 0.0.0.0 --port 8000
# Terminal 2 : URL publique (ne plus fermer ensuite !)
ngrok http 8000
# Terminal 3 : nouveau match, 1 min réelle = 10 min de match, comptages réalistes aux 10 arrêts
python simulation/fake_counts.py --reset --speed 10
# QR codes : ouvrir https://xxxx.ngrok-free.app/qr  (ou : python tools/make_qr.py https://xxxx.ngrok-free.app)
```

Remettre la démo à zéro : bouton « Neustart » du tableau de bord, ou `python simulation/fake_counts.py --reset`.

## Structure

```
backend/scheduler.py    Logique : 10 arrêts, créneaux, priorités, file d'attente, recommandations (sans dépendance)
backend/main.py         API FastAPI, horloge de démo, QR codes, clé police
backend/db.py           Accès SQLite : création, courbes simulées, historique pour les graphiques
db/schema.sql           Schéma SQL (tables + vues) — aucune donnée personnelle
db/queries.sql          Requêtes utiles : sqlite3 betze_takt.db < db/queries.sql
db/seed.py              python -m db.seed : crée la base et calcule les courbes SANS / AVEC Betze-Takt
simulation/crowd.py     Modèle de foule minute par minute (hypothèses en haut du fichier)
simulation/fake_counts.py  Comptages en direct pour la démo (suit l'horloge de démo)
simulation/simulate.py  Ancienne simulation avant / après (graphiques matplotlib)
static/fan.html         Page fan (DE/EN)
static/dashboard.html   Lagebild (DE/EN, Chart.js)
static/qr.html          Page des QR codes
static/img/             Photos (voir static/img/CREDITS.md : droits à vérifier)
tools/make_qr.py        QR codes en PNG, hors ligne
```

## Les 10 arrêts

| | Arrêt | Vers | Type | Source |
|---|---|---|---|---|
| A | Kantstraße (Tankstelle) | P+R KL-Ost / Schweinsdell | Shuttle SWK | swk-kl.de |
| B | Fritz-Walter-Str. / Hegelstraße | P+R Uni (Bremerstraße/Dunkeltälchen) | Shuttle SWK | swk-kl.de + presse |
| C | Stadion Nord | Hauptbahnhof | Sonderbus | hypothèse |
| D | Betzenberg | Stadtmitte | Linie 105 | arrêt réel |
| E | Lassallestraße | Hauptbahnhof | Linie 105 | arrêt réel |
| F | Leibnizstraße | Stadtmitte | Linie 107 | arrêt réel |
| G | Voltairestraße | Universität | Linie 106 | arrêt réel |
| H | Barbarossastraße | Stadtmitte | Linie 102 | hypothèse |
| I | Trippstadter Straße | Universität | Linie 115 | arrêt réel |
| J | Hauptbahnhof (Busbahnhof) | Stadtmitte | Linien 102/105/107 | swk-kl.de |

Coordonnées, numéros de ligne, fréquences et capacités sont **approximatifs** : à vérifier avec le plan SWK avant toute utilisation réelle.

## API

| Méthode | Chemin | Rôle |
|---|---|---|
| POST | `/api/slot` | `train_time` (HH:MM ou vide), `reduced_mobility`, `group_size`, `choice` (now/stay/walk), `destination`, `lang` → arrêt, ligne, heure, bonus |
| POST | `/api/report` | Bouton « Arrêt bondé » (`stop`), limité à 1 toutes les 2 min par appareil |
| POST | `/api/count` · `/api/counts` | Comptage d'un arrêt, ou de plusieurs (`counts: [...]`) — boîtier KL-Notnetz ou simulation |
| POST | `/api/police` | `kantstrasse_closed`, `info_only`, `close_stop`, `open_stop` (en-tête `X-Police-Key` si `POLICE_KEY`) |
| GET | `/api/dashboard` | Arrêts, files, recommandations (`actions`), indicateurs, horloge |
| GET | `/api/history` | Courbes : direct par arrêt, référence SANS et prévision AVEC Betze-Takt, créneaux par 5 min, journal police |
| GET | `/api/clock` | Horloge de démo (minute après le coup de sifflet) |
| POST | `/api/reset` | Nouveau match : `whistle` (HH:MM), `speed` (1 à 60) |
| GET | `/qr/fan.png` · `/qr/dashboard.png?key=…` | QR codes |

## Ordre de priorité

1. **Train** → navette vers la gare qui arrive au moins 10 min avant le train
2. **Mobilité réduite** → navette accessible, places réservées (25 % de chaque navette)
3. **Groupes / fan-clubs** → un créneau pour tout le groupe
4. **Les autres** → l'arrêt le moins chargé ; Bleib-Bonus = départ 30 min plus tard

La police garde la main : fermer un arrêt, Kantstraße fermée (détour), mode information seulement.

## Nos hypothèses (simulation)

Toutes en haut de `simulation/crowd.py` et de `backend/scheduler.py` : ~46 000 spectateurs, ~11 000 rentrent en bus,
shuttles SWK de 110 places toutes les 3 min, lignes renforcées toutes les 3 à 8 min, bouchons jusqu'à x2,3 au pic,
avec Betze-Takt 10 % à pied, 30 % de Bleib-Bonus et 25 % de fans « egal » envoyés vers l'arrêt le moins chargé.
Résultat : attente moyenne ~32 min → ~20 min, pic 7 300 → 4 000 personnes qui attendent.
**Ce sont des hypothèses de démonstration, pas des mesures** : à dire au jury.
