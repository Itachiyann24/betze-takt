"""Gérer les comptes admin du tableau de bord (police / ville / SWK).

    python -m tools.admin add <nom>       # demande le mot de passe deux fois (rien ne s'affiche en tapant)
    python -m tools.admin list
    python -m tools.admin remove <nom>

Le mot de passe n'est jamais passé en argument (il resterait dans l'historique du terminal)
et n'est stocké que haché (PBKDF2) dans betze_takt.db.
"""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import auth, db  # noqa: E402


def main(argv: list[str]) -> int:
    db.init()
    if len(argv) >= 2 and argv[0] == "add":
        name = argv[1]
        pw = getpass.getpass(f"Passwort für {name}: ")
        if pw != getpass.getpass("Passwort wiederholen: "):
            print("Die Passwörter sind verschieden.")
            return 1
        try:
            auth.create_admin(name, pw)
        except ValueError as e:
            print(e)
            return 1
        print(f"Admin {name} angelegt. Anmelden auf /dashboard.")
        return 0
    if argv[:1] == ["list"]:
        names = auth.list_admins()
        print("\n".join(names) if names else "Noch kein Admin. Anlegen: python -m tools.admin add <name>")
        return 0
    if len(argv) >= 2 and argv[0] == "remove":
        print("Gelöscht." if auth.delete_admin(argv[1]) else "Unbekannter Admin.")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
