"""Import limité aux prénoms, identifiants et classes. Simulation par défaut."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3

from dotenv import load_dotenv
import psycopg


class Refus(Exception):
    pass


def lire(source):
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("SELECT data FROM classroom WHERE id=1").fetchone()
        return json.loads(row[0])["K"] if row else []


def importer(db, enfants, prof, appliquer):
    if not appliquer:
        db.execute("SET TRANSACTION READ ONLY")
    db.execute("SET LOCAL search_path TO eduvia")
    if appliquer:
        # Même verrou que les sauvegardes de classe de l'application.
        db.execute("SELECT pg_advisory_xact_lock(194527311)")
    if not db.execute("SELECT 1 FROM accounts WHERE username=%s AND role='teacher'",
                      (prof,)).fetchone():
        raise Refus("Créer d’abord le compte professeur dans Eduvia sur Supabase.")
    row = db.execute("SELECT data FROM classroom WHERE id=1").fetchone()
    data = json.loads(row[0]) if row else {"K": [], "L": [], "revision": 0}
    row = db.execute("SELECT names FROM groups_by_teacher WHERE teacher=%s", (prof,)).fetchone()
    groupes = json.loads(row[0]) if row else []
    existants = {k["id"]: k for k in data["K"]}
    vus = set()
    ajouts = []
    for k in enfants:
        ident, nom, groupe = k["id"], k["n"], k.get("group", "")
        if (not re.fullmatch("[0-9]{3,12}", ident) or ident in vus
                or not nom.strip() or len(nom) > 100
                or (groupe and (not groupe.strip() or len(groupe) > 60))):
            raise Refus("Identifiant en double ou fiche locale invalide.")
        vus.add(ident)
        fiche = dict(id=ident, n=nom, group=groupe, owner=prof)
        if ident in existants:
            if any(existants[ident].get(key, "") != value for key, value in fiche.items()):
                raise Refus("Identifiant déjà attribué à une fiche différente. Import bloqué.")
            continue
        ajouts.append(dict(fiche, h=[]))
        if groupe and groupe not in groupes:
            groupes.append(groupe)
    if appliquer and ajouts:
        data["K"].extend(ajouts)
        db.execute("""INSERT INTO classroom(id,data) VALUES(1,%s)
                      ON CONFLICT(id) DO UPDATE SET data=excluded.data""", (json.dumps(data),))
        db.execute("""INSERT INTO groups_by_teacher(teacher,names,version) VALUES(%s,%s,1)
                      ON CONFLICT(teacher) DO UPDATE SET names=excluded.names,
                      version=groups_by_teacher.version+1""", (prof, json.dumps(groupes)))
    return len(ajouts)


def main():
    load_dotenv(Path.cwd() / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path,
                        default=Path(os.getenv("NOUR_DATA_DIR", ".")) / "courses.db")
    parser.add_argument("--prof", help="Identifiant du professeur sur Supabase")
    parser.add_argument("--origine", help="Professeur local à sélectionner si plusieurs existent")
    parser.add_argument("--appliquer", action="store_true")
    args = parser.parse_args()
    enfants = lire(args.source)
    print(f"Élèves dans la base locale : {len(enfants)}")
    if not enfants or not args.prof:
        return
    if args.origine:
        enfants = [k for k in enfants if k.get("owner") == args.origine.lower()]
        if not enfants:
            raise Refus("Aucun élève pour ce professeur local.")
    elif len({k.get("owner") for k in enfants}) > 1:
        raise Refus("Plusieurs propriétaires. Sélectionner le professeur local avec --origine.")
    url = os.getenv("DATABASE_URL")
    if not url:
        raise Refus("DATABASE_URL manque dans le fichier .env.")
    with psycopg.connect(url, sslmode="require", connect_timeout=10) as db:
        nombre = importer(db, enfants, args.prof.lower(), args.appliquer)
    print("Import terminé." if args.appliquer else "Simulation sans écriture.")
    print(f"Ajouts : {nombre} | Déjà présents : {len(enfants)-nombre}")


if __name__ == "__main__":
    try:
        main()
    except Refus as erreur:
        raise SystemExit(str(erreur)) from None
    except sqlite3.Error:
        raise SystemExit("Vérifier le chemin de courses.db et la table classroom.") from None
    except psycopg.Error:
        raise SystemExit("Vérifier la connexion Supabase, les tables Eduvia et les droits.") from None
    except (KeyError, TypeError, ValueError, AttributeError):
        raise SystemExit("Format de données incompatible. Vérifier les bases.") from None
