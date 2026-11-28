-- Requêtes utiles pour le jury ou le débogage :
--   sqlite3 betze_takt.db < db/queries.sql
.headers on
.mode column

-- 1. Les 10 arrêts et leur capacité par heure
SELECT id, name, dest, kind, line, seats, headway_min, seats * 60 / headway_min AS capacity_per_hour, source
FROM stops ORDER BY id;

-- 2. Les courbes enregistrées et leur pic
SELECT * FROM v_match_summary;

-- 3. Référence SANS Betze-Takt contre prévision AVEC : total qui attend, toutes les 10 minutes
SELECT r.minute,
       r.waiting AS ohne_betze_takt,
       f.waiting AS mit_betze_takt
FROM v_total_per_minute r
JOIN matches mr ON mr.id = r.match_id AND mr.kind = 'reference'
JOIN v_total_per_minute f ON f.minute = r.minute
JOIN matches mf ON mf.id = f.match_id AND mf.kind = 'forecast'
WHERE r.minute % 10 = 0
ORDER BY r.minute;

-- 4. Arrêt le plus chargé de la référence
SELECT stop_id, MAX(waiting) AS peak FROM sim_series s
JOIN matches m ON m.id = s.match_id AND m.kind = 'reference'
GROUP BY stop_id ORDER BY peak DESC;

-- 5. Match en direct : créneaux donnés par type
SELECT kind, SUM(fans) AS fans FROM v_slots_per_5min
WHERE match_id = (SELECT MAX(id) FROM matches WHERE kind = 'live')
GROUP BY kind;

-- 6. Journal police du match en direct
SELECT ROUND(minute, 1) AS minute, action, value, admin FROM police_events
WHERE match_id = (SELECT MAX(id) FROM matches WHERE kind = 'live') ORDER BY ts;
