"""Create a private local snapshot while the application is stopped."""
import os
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from contextlib import closing

from dotenv import load_dotenv


def backup(root, target):
    database = root / 'courses.db'
    if not database.is_file():
        raise FileNotFoundError(database)
    target.mkdir(parents=True, exist_ok=False)
    with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(target / 'courses.db')) as copy:
        source.backup(copy)
        if copy.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'"
        ).fetchone():
            copy.execute("DELETE FROM sessions")
        if copy.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='key_requests'").fetchone():
            copy.execute("DELETE FROM key_requests")
        if copy.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='password_resets'").fetchone():
            copy.execute("DELETE FROM password_resets")
        copy.commit()
        if copy.execute("PRAGMA integrity_check").fetchone()[0] != 'ok':
            raise RuntimeError('Copie SQLite invalide')
    shutil.copytree(root / 'storage', target / 'storage', ignore=shutil.ignore_patterns('audio'))


if __name__ == '__main__':
    load_dotenv()
    destination = Path('backups') / datetime.now().strftime('%Y%m%d-%H%M%S')
    backup(Path(os.getenv('NOUR_DATA_DIR', '.')), destination)
    print('Sauvegarde terminée', destination.resolve())
