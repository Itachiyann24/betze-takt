"""Comptes admin (police / ville / SWK) : mots de passe hachés et sessions.

- Mot de passe : PBKDF2-HMAC-SHA256 (bibliothèque standard), sel aléatoire, jamais stocké en clair.
- Session : jeton aléatoire envoyé dans un cookie HttpOnly ; la base ne garde que son empreinte SHA-256.

Créer un admin :  python -m tools.admin add <nom>
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from pathlib import Path

from . import db

ITERATIONS = 200_000
SESSION_HOURS = 12
MIN_PASSWORD_LEN = 8
_DUMMY_HASH = None   # pour que « utilisateur inconnu » prenne autant de temps que « mauvais mot de passe »


def hash_password(password: str, salt: str | None = None, iterations: int = ITERATIONS) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt, expected = stored.split("$")
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations))
    return hmac.compare_digest(dk.hex(), expected)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# --- Comptes -------------------------------------------------------------------
def create_admin(username: str, password: str, path: Path | None = None) -> None:
    username = username.strip()
    if not username or len(username) > 40:
        raise ValueError("Benutzername: 1 bis 40 Zeichen")
    if len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"Passwort: mindestens {MIN_PASSWORD_LEN} Zeichen")
    with db.connect(path or db.DEFAULT_DB) as con:
        con.execute("INSERT OR REPLACE INTO admins (username, password_hash, created_ts) VALUES (?,?,?)",
                    (username, hash_password(password), time.time()))
        con.execute("DELETE FROM sessions WHERE username = ?", (username,))   # nouveau mot de passe : on déconnecte


def delete_admin(username: str, path: Path | None = None) -> bool:
    with db.connect(path or db.DEFAULT_DB) as con:
        con.execute("DELETE FROM sessions WHERE username = ?", (username,))
        return con.execute("DELETE FROM admins WHERE username = ?", (username,)).rowcount > 0


def list_admins(path: Path | None = None) -> list[str]:
    with db.connect(path or db.DEFAULT_DB) as con:
        return [r["username"] for r in con.execute("SELECT username FROM admins ORDER BY username")]


def authenticate(username: str, password: str, path: Path | None = None) -> bool:
    global _DUMMY_HASH
    with db.connect(path or db.DEFAULT_DB) as con:
        row = con.execute("SELECT password_hash FROM admins WHERE username = ?", (username.strip(),)).fetchone()
    if row is None:
        _DUMMY_HASH = _DUMMY_HASH or hash_password(secrets.token_hex(8))
        verify_password(password, _DUMMY_HASH)
        return False
    return verify_password(password, row["password_hash"])


# --- Sessions ------------------------------------------------------------------
def create_session(username: str, path: Path | None = None) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    with db.connect(path or db.DEFAULT_DB) as con:
        con.execute("DELETE FROM sessions WHERE expires_ts < ?", (now,))
        con.execute("INSERT INTO sessions (token_hash, username, created_ts, expires_ts) VALUES (?,?,?,?)",
                    (_token_hash(token), username, now, now + SESSION_HOURS * 3600))
    return token


def session_user(token: str | None, path: Path | None = None) -> str | None:
    if not token:
        return None
    with db.connect(path or db.DEFAULT_DB) as con:
        row = con.execute("SELECT username FROM sessions WHERE token_hash = ? AND expires_ts > ?",
                          (_token_hash(token), time.time())).fetchone()
    return row["username"] if row else None


def delete_session(token: str | None, path: Path | None = None) -> None:
    if token:
        with db.connect(path or db.DEFAULT_DB) as con:
            con.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
