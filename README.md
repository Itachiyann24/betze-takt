# Betze-Takt ⚽

**42-Hackathon Kaiserslautern · Track 3 · 28.11.2026**
Équipe : Yann Lemogoun, Yvan

> Après un match au Betze, tout le monde part en même temps et attend des heures sa navette.
> **Betze-Takt étale les départs** : ceux qui ont un train ou une mobilité réduite passent en premier,
> les autres partent maintenant, restent 30 min avec le **Bleib-Bonus**, ou descendent à pied.
> **Mêmes navettes, un tiers d'attente en moins, et les prioritaires partent en premier.**
> Avec une voie réservée aux navettes (décision police / ville), l'attente tombe sous 10 min.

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
| http://localhost:8000/dashboard | Lagebild police / ville / SWK (accès direct, sans connexion) : graphiques dans le temps, 10 arrêts, commandes |
| http://localhost:8000/qr | QR code des fans à projeter ou imprimer → https://overshoot-saline-debtor.ngrok-free.dev (les admins ouvrent /dashboard directement) |
| http://localhost:8000/docs | Documentation interactive de l'API |

### Pour la démo devant le jury

```bash
# Terminal 1 : l'API
uvicorn backend.main:app --host 0.0.0.0 --port 8000
# Terminal 2 : URL publique (ne plus fermer ensuite !)
ngrok http --url=overshoot-saline-debtor.ngrok-free.dev 8000   # anciennes versions : --domain=…
# Terminal 3 : nouveau match, 1 min réelle = 10 min de match, comptages réalistes aux 10 arrêts
python simulation/fake_counts.py --reset --speed 10
# QR codes : ouvrir /qr (ou : python tools/make_qr.py) → toujours https://overshoot-saline-debtor.ngrok-free.dev
```

Remettre la démo à zéro : bouton « Neustart » du tableau de bord, ou `python simulation/fake_counts.py --reset`.

### Scénario de démo (environ 3 min)

Avant le pitch : API + ngrok lancés, `/dashboard` ouvert (ordinateur projeté), `/qr` affiché.
**Ne lancer `fake_counts.py` qu'au moment indiqué.** Avec `--speed 20`, 1 s réelle = 20 s de match :
le pic (minute 25 à 50 après le coup de sifflet) arrive environ 1 min 15 après le lancement.

| Moment | Qui | Action | Ce que le jury voit |
|---|---|---|---|
| 0:00 | Yann | Le problème : ~11 000 fans en bus partent en même temps, ~32 min d'attente en moyenne | Diapositive |
| 0:30 | Yvan | Montre le QR code : le jury scanne avec son téléphone | Page fan (photos, carte live) |
| 0:45 | Yvan | Sur son téléphone : train à 18:12 → créneau prioritaire | « Du erreichst deinen Zug » |
| 1:00 | Yann | Lance `python simulation/fake_counts.py https://xxxx.ngrok-free.app --reset --speed 20` | Les files montent, la courbe live démarre |
| 1:15 | Yann | Explique les 3 choix : partir maintenant, Bleib-Bonus, à pied | Page fan |
| 1:40 | Yann | Les premiers arrêts passent au **rouge** (D, puis A, F, I, J) | Alerte + recommandation « Busspur » |
| 1:55 | Yann | Clique **Busspur für Shuttles** (rôle de la police) | Bouton « Ja », entrée dans le journal |
| 2:10 | Yann | Les files fondent, la courbe live passe sous les deux simulations | Graphique « Wartende über die Zeit » |
| 2:30 | Yann | Chiffres de la simulation (`python -m simulation.crowd` : 32 → 20 min, 7 min avec voie réservée) + **limites** | Diapositive |

Phrases clés : « mêmes navettes, un tiers d'attente en moins » ; « l'application ne règle pas les voitures,
elle donne à la police les chiffres pour ouvrir la voie réservée » ; « ce sont des hypothèses, pas des mesures ».

Si quelque chose casse : bouton « Neustart », relancer `fake_counts.py`, et montrer les graphiques.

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
tools/admin.py          Comptes admin : python -m tools.admin add|list|remove <nom>
backend/auth.py         Mots de passe (PBKDF2) et sessions
```

## Une seule logique pour toutes les pages

- Page fan, carte, liste, bandeau, tableau de bord et graphiques lisent **les mêmes données** (`/api/dashboard`, `/api/history`)
  sur **la même horloge de match** (« Neustart » + vitesse dans le tableau de bord).
- **Données réelles par défaut** : le tableau de bord et les graphiques ne bougent qu'avec les réservations des fans
  (page fan) et les comptages reçus (`POST /api/count(s)`, `fake_counts.py`, boîtier). Rien n'augmente tout seul.
- Un fan inscrit par l'appli compte dans « Wartende » **dès sa réservation** (en route vers l'arrêt) jusqu'au départ
  de son bus ; avec le Bleib-Bonus, seulement après ses 30 min au stade.
- **Foule intégrée (option)** : `DEMO_CROWD=1` dans `.env` fait calculer au serveur une foule simulée
  (`simulation/crowd.py`), remplacée par les vrais comptages dès qu'ils arrivent.

## Accès au tableau de bord

- Par défaut, la police ouvre `/dashboard` **sans se connecter** (commandes comprises). Le journal note « Polizei ».
  ⚠️ Toute personne qui connaît l'adresse `/dashboard` peut alors fermer des arrêts : ne pas la publier.
- Pour exiger une connexion : `DASHBOARD_LOGIN=1` dans `.env` (ou dans les variables d'environnement de Render).
- Créer un compte : `python -m tools.admin add <nom>` (mot de passe d'au moins 8 caractères, tapé deux fois, invisible).
  Ou `ADMIN_USER` / `ADMIN_PASSWORD` dans `.env` : le compte est créé au démarrage s'il n'y a encore aucun admin.
- Les mots de passe sont stockés **hachés** (PBKDF2-SHA256, sel aléatoire) dans la table `admins` ; les sessions
  dans `sessions` (empreinte du jeton seulement). Chaque commande police est journalisée avec le nom de l'admin.
- `POLICE_KEY` reste possible pour les scripts (`fake_counts.py --reset`), envoyé dans l'en-tête `X-Police-Key`.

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
| POST | `/api/login` · `/api/logout` · GET `/api/me` | Connexion admin (cookie de session HttpOnly, 12 h ; 5 essais ratés → pause de 5 min) |
| POST | `/api/police` | `kantstrasse_closed`, `bus_lane`, `info_only`, `close_stop`, `open_stop` — libre par défaut ; admin connecté si `DASHBOARD_LOGIN=1` (ou en-tête `X-Police-Key`) |
| GET | `/api/dashboard` | Arrêts, files, recommandations (`actions`), indicateurs, horloge |
| GET | `/api/history` | Courbes : direct par arrêt, référence SANS et prévision AVEC Betze-Takt, créneaux par 5 min, journal police |
| GET | `/api/clock` | Horloge de démo (minute après le coup de sifflet) |
| POST | `/api/reset` | Nouveau match : `whistle` (HH:MM), `speed` (1 à 60) |
| GET | `/qr/fan.png` · `/qr/dashboard.png` | QR codes (PNG) |

## Ordre de priorité

1. **Train** → navette vers la gare qui arrive au moins 10 min avant le train
2. **Mobilité réduite** → navette accessible, places réservées (25 % de chaque navette)
3. **Groupes / fan-clubs** → un créneau pour tout le groupe
4. **Les autres** → l'arrêt le moins chargé ; Bleib-Bonus = départ 30 min plus tard

La police garde la main : fermer un arrêt, Kantstraße fermée (détour), voie réservée aux navettes
(les bus évitent les bouchons : −10 min par trajet), mode information seulement.

## Nos hypothèses (simulation)

Toutes en haut de `simulation/crowd.py` et de `backend/scheduler.py` : ~46 000 spectateurs, ~11 000 rentrent en bus,
shuttles SWK de 110 places toutes les 3 min, lignes renforcées toutes les 3 à 8 min, bouchons jusqu'à x2,3 au pic,
avec Betze-Takt 10 % à pied, 30 % de Bleib-Bonus et 25 % de fans « egal » envoyés vers l'arrêt le moins chargé.
Résultat : attente moyenne ~32 min → ~20 min, pic 7 300 → 4 000 personnes qui attendent.
Avec en plus la voie réservée aux navettes : ~7 min. Ancienne simulation (6 000 fans, 3 arrêts) avec test de
robustesse : `simulation/simulate.py` et `simulation/resultats.md`. Betze-Takt seul ne réduit pas les bouchons
(les voitures saturent la route) ; le gain vient de l'étalement des départs, de la priorité et de la voie réservée.
**Ce sont des hypothèses de démonstration, pas des mesures** : à dire au jury.
