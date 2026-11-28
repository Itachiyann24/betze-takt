# Règles d'équipe Betze-Takt

## Organisation
- Rôles fixes : **Yann** = back-end, algorithme, simulation, DevOps · **Yvan** = front-end, tableau de bord, présentation.
- Priorités : `prio:critique` (rouge) → `prio:haute` (orange) → `prio:moyenne` (jaune) → `prio:apres` (vert, après le lancement).
- Maximum **2 tâches en cours** par personne. On s'assigne la tâche (Assignees) **avant** de commencer.
- On met à jour la tâche à chaque étape (cases cochées, commentaire si blocage).
- Un seul contact avec les organisateurs : **Yann** (contact track : Johannes Korz).

## Git
- **1 tâche = 1 branche = 1 PR.** Personne ne pousse directement sur `main` (hook `pre-push`).
- Branche : `type/numero-description` → `feat/4-fan-page`, `fix/3-slot-api`, `chore/1-project-setup`, `docs/10-slides`.
- Commits : Conventional Commits en anglais, avec le numéro → `feat(fan): add reduced mobility option (#4)`. Pas d'émojis.
- Avant chaque push : `python3 -m unittest discover -s tests` + l'app démarre en local.
- PR : utiliser le modèle (What this PR does / Notes for the reviewer / How to test), relue par l'autre membre (5 min max), puis **Squash and merge**.

## Secrets
- Jamais de token, mot de passe ou clé dans le code, un message ou une capture d'écran.
- Les valeurs locales vont dans `.env` (ignoré par Git) ; `.env.example` liste les noms sans valeurs.

## Définition de terminé
Une tâche est terminée quand : le code est fusionné dans `main` via PR, la CI est verte, la démo de la tâche fonctionne sur `main`, la tâche GitHub est fermée.

## Calendrier (28.11.2026)
| Sprint | Horaire | Objectif |
|---|---|---|
| S1 | 15:15 – 16:30 | Base technique + API + page fan en 4G (point de contrôle 16:30) |
| S2 | 16:30 – 18:15 | Tableau de bord, simulation, sondage, diapositives |
| Gel | 18:15 | Plus de nouvelles fonctionnalités |
| S3 | 18:15 – 19:45 | Test complet, QR code, répétitions du pitch |
| Remise | **19:45** (limite 20:00) | |

Rituels : point de 2 min à 16:30, 18:15 et 19:15 (fait / à faire / bloqué).
