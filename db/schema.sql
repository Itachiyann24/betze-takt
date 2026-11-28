-- Betze-Takt : base de données SQLite.
-- AUCUNE donnée personnelle : pas de nom, pas de téléphone, pas d'adresse IP, pas de position.
--
--   python -m db.seed            (crée betze_takt.db et le remplit)
--   sqlite3 betze_takt.db < db/queries.sql
--
-- user_version = version du schéma : si elle change, l'API recrée la base (données de démo).
PRAGMA user_version = 4;
PRAGMA foreign_keys = ON;

-- Les 10 arrêts autour du Fritz-Walter-Stadion
CREATE TABLE IF NOT EXISTS stops (
    id          TEXT PRIMARY KEY,           -- 'A' .. 'J'
    name        TEXT NOT NULL,
    dest        TEXT NOT NULL,              -- Hbf, Stadtmitte, P+R KL-Ost, P+R Uni, Universität
    kind        TEXT NOT NULL,              -- Shuttle, Sonderbus, Linienbus
    line        TEXT,
    lat         REAL,
    lon         REAL,
    walk_min    INTEGER,                    -- minutes à pied depuis le stade
    seats       INTEGER NOT NULL,           -- places par bus
    headway_min INTEGER NOT NULL,           -- un départ toutes les N minutes
    accessible  INTEGER NOT NULL DEFAULT 0, -- 1 = sans marche
    via_kant    INTEGER NOT NULL DEFAULT 0, -- 1 = passe par la Kantstraße
    source      TEXT                        -- SWK, Linie, Annahme
);

-- Un match = une courbe. kind : live (aujourd'hui), reference (simulé sans Betze-Takt), forecast (simulé avec)
CREATE TABLE IF NOT EXISTS matches (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    label         TEXT NOT NULL,
    kind          TEXT NOT NULL CHECK (kind IN ('live', 'reference', 'forecast')),
    whistle_ts    REAL,                     -- horodatage du coup de sifflet final (horloge de démo)
    whistle_clock TEXT,                     -- '17:20'
    attendance    INTEGER,
    bus_fans      INTEGER,
    created_ts    REAL NOT NULL
);

-- Comptages en direct (boîtier KL-Notnetz ou simulation/fake_counts.py)
CREATE TABLE IF NOT EXISTS counts (
    id         INTEGER PRIMARY KEY,
    match_id   INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    ts         REAL NOT NULL,
    minute     REAL NOT NULL,               -- minutes depuis le coup de sifflet
    stop_id    TEXT NOT NULL REFERENCES stops(id),
    waiting    INTEGER CHECK (waiting IS NULL OR waiting >= 0),
    boardings  INTEGER CHECK (boardings IS NULL OR boardings >= 0)
);
CREATE INDEX IF NOT EXISTS idx_counts_match_minute ON counts (match_id, minute);

-- Courbes simulées (référence / prévision), une ligne par minute et par arrêt
CREATE TABLE IF NOT EXISTS sim_series (
    match_id   INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    minute     INTEGER NOT NULL,
    stop_id    TEXT NOT NULL REFERENCES stops(id),
    waiting    INTEGER NOT NULL,
    boardings  INTEGER NOT NULL,
    PRIMARY KEY (match_id, minute, stop_id)
);

-- Créneaux donnés aux fans (anonymes)
CREATE TABLE IF NOT EXISTS slots (
    id         INTEGER PRIMARY KEY,
    match_id   INTEGER REFERENCES matches(id) ON DELETE CASCADE,
    ts         REAL NOT NULL,
    minute     REAL,
    status     TEXT NOT NULL,               -- now, stay, walk, priority, train_ok, train_risk, full, info_only
    stop_id    TEXT REFERENCES stops(id),
    departure  TEXT,
    group_size INTEGER NOT NULL CHECK (group_size BETWEEN 1 AND 20),
    wait_from  REAL,                        -- minutes depuis le coup de sifflet : le fan arrive à l'arrêt
    wait_until REAL                         -- minutes depuis le coup de sifflet : son bus part
);
CREATE INDEX IF NOT EXISTS idx_slots_match_minute ON slots (match_id, minute);

-- Bouton « Haltestelle überfüllt »
CREATE TABLE IF NOT EXISTS reports (
    id       INTEGER PRIMARY KEY,
    match_id INTEGER REFERENCES matches(id) ON DELETE CASCADE,
    ts       REAL NOT NULL,
    minute   REAL,
    stop_id  TEXT NOT NULL REFERENCES stops(id)
);

-- Journal des commandes police (traçabilité)
CREATE TABLE IF NOT EXISTS police_events (
    id       INTEGER PRIMARY KEY,
    match_id INTEGER REFERENCES matches(id) ON DELETE CASCADE,
    ts       REAL NOT NULL,
    minute   REAL,
    action   TEXT NOT NULL,                 -- kantstrasse_closed, bus_lane, info_only, close_stop, open_stop
    value    TEXT,
    admin    TEXT                           -- compte admin qui a cliqué (ou « script »)
);

-- Comptes admin (police / ville / SWK) : mot de passe haché (PBKDF2), jamais en clair
CREATE TABLE IF NOT EXISTS admins (
    username      TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    created_ts    REAL NOT NULL
);

-- Sessions de connexion : seule l'empreinte SHA-256 du jeton est stockée
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    username   TEXT NOT NULL REFERENCES admins(username) ON DELETE CASCADE,
    created_ts REAL NOT NULL,
    expires_ts REAL NOT NULL
);

-- ---------------------------------------------------------------- VUES
-- Attente par arrêt et par minute (match en direct)
CREATE VIEW IF NOT EXISTS v_live_per_minute AS
SELECT match_id, CAST(minute AS INTEGER) AS minute, stop_id,
       CAST(ROUND(AVG(waiting)) AS INTEGER) AS waiting, SUM(boardings) AS boardings
FROM counts
WHERE waiting IS NOT NULL
GROUP BY match_id, CAST(minute AS INTEGER), stop_id;

-- Total des personnes qui attendent, par minute, pour TOUTES les courbes (direct + simulées)
CREATE VIEW IF NOT EXISTS v_total_per_minute AS
SELECT match_id, minute, SUM(waiting) AS waiting FROM v_live_per_minute GROUP BY match_id, minute
UNION ALL
SELECT match_id, minute, SUM(waiting) FROM sim_series GROUP BY match_id, minute;

-- Créneaux par tranche de 5 minutes et par type
CREATE VIEW IF NOT EXISTS v_slots_per_5min AS
SELECT match_id,
       CAST(minute / 5 AS INTEGER) * 5 AS bucket,
       CASE WHEN status IN ('train_ok', 'train_risk', 'priority') THEN 'priority' ELSE status END AS kind,
       SUM(group_size) AS fans
FROM slots
WHERE status IN ('now', 'stay', 'walk', 'priority', 'train_ok', 'train_risk')
GROUP BY match_id, bucket, kind;

-- Chiffres clés par courbe
CREATE VIEW IF NOT EXISTS v_match_summary AS
SELECT m.id AS match_id, m.label, m.kind,
       MAX(t.waiting) AS peak_waiting,
       (SELECT minute FROM v_total_per_minute x WHERE x.match_id = m.id ORDER BY waiting DESC LIMIT 1) AS peak_minute
FROM matches m LEFT JOIN v_total_per_minute t ON t.match_id = m.id
GROUP BY m.id;
