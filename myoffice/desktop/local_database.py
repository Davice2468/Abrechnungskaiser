"""SQLite adapter for explicit local desktop mode, without remote requests."""
import os
import sqlite3
from datetime import datetime
from pathlib import Path


def install(namespace):
    root = Path(os.environ['MYOFFICE_DESKTOP_DATA']) / 'local'
    databases = root / 'databases'
    databases.mkdir(parents=True, exist_ok=True)

    def connect(path, **kwargs):
        con = sqlite3.connect(path, **kwargs)
        con.execute('PRAGMA foreign_keys=ON')
        return con

    class Backup:
        def __init__(self, path):
            self.path = path
            self.name = path.name
            self.size = path.stat().st_size
            self.mtime = path.stat().st_mtime

        def stat(self):
            return self.path.stat()

        def download(self):
            return self.path.read_bytes()

    def backup(path):
        folder = root / 'backups'
        folder.mkdir(exist_ok=True)
        target = folder / f'{Path(path).stem}-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite3'
        source = connect(path)
        destination = connect(target)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        return Backup(target)

    namespace.update(
        connect=connect,
        DatabaseDirectory=lambda: databases,
        database_path=lambda value: Path(value),
        location=lambda program, name: root / f'{name}.sqlite3',
        program_directory=lambda program: root,
        backup_database=backup,
        list_backups=lambda path: [Backup(p) for p in sorted((root/'backups').glob(f'{Path(path).stem}-*.sqlite3'), reverse=True)],
        connection_info=lambda program: [],
    )
