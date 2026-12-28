from __future__ import annotations

import json
import os
import re
import sqlite3
from . import database_client as _melidb

import uuid
import shutil
import secrets
from datetime import datetime, date, timedelta
from dataclasses import dataclass
from pathlib import Path

from .schema import SCHEMA_VERSION, initialize_database, utc_now
from .document_math import calculate_document
from .testdata_fixtures import build_fictional_sender, footer_columns_template

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = _melidb.program_directory("melibill")
DATABASE_DIR = _melidb.DatabaseDirectory()
REGISTRY_PATH = _melidb.location("melibill", "registry")
BACKUP_DIR = DATA_DIR / "backups"

MAIN_ID = "main"
MAIN_FILENAME = "main.sqlite3"
MAIN_DISPLAY_NAME = "Lokale Hauptdatenbank" if os.environ.get("MYOFFICE_DESKTOP_MODE") == "local" else "Hauptdatenbank - MeliCon GmbH"


@dataclass
class DatabaseInfo:
    id: str
    name: str
    filename: str
    is_main: bool
    created_at: str

    @property
    def path(self) -> Path:
        return DATABASE_DIR / self.filename


def connect_registry() -> sqlite3.Connection:
    con = _melidb.connect(REGISTRY_PATH)
    con.row_factory = sqlite3.Row
    return con


def bootstrap() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DATABASE_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    con = connect_registry()
    created_main_registration = False
    try:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS databases (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                filename TEXT NOT NULL UNIQUE,
                is_main INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        main = con.execute("SELECT * FROM databases WHERE id = ?", (MAIN_ID,)).fetchone()
        if not main:
            con.execute(
                "INSERT INTO databases(id, name, filename, is_main, created_at) VALUES (?, ?, ?, 1, ?)",
                (MAIN_ID, MAIN_DISPLAY_NAME, MAIN_FILENAME, utc_now()),
            )
            created_main_registration = True
        defaults = {
            "server_id": str(uuid.uuid4()),
            "server_name": "MeliCon ERP-Server",
            "preferred_host": "127.0.0.1",
            "bind_host": "0.0.0.0",
            "port": "5001",
            "scheme": "http",
        }
        for key, value in defaults.items():
            con.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value))
        # MyOffice itself terminates no TLS. HTTPS belongs in front of it at a
        # reverse proxy; retaining an old `https` value would advertise an URL
        # on which Waitress does not actually speak TLS.
        con.execute("UPDATE settings SET value='http' WHERE key='scheme' AND lower(value)<>'http'")
        con.commit()
    finally:
        con.close()

    # Migrate every *existing* registered database. A database file that
    # disappears after it was registered is a data-loss condition and must not
    # silently be replaced by a fresh empty database. Only the main database
    # created during this very bootstrap may legitimately be missing.
    for info in list_databases():
        if info.path.exists():
            try:
                probe = _melidb.connect(info.path)
                row = probe.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
                old_version = int(row[0]) if row and str(row[0]).isdigit() else 0
            except Exception:
                old_version = 0
            finally:
                try:
                    probe.close()
                except Exception:
                    pass
            if old_version and old_version < SCHEMA_VERSION:
                backup_database(info.id, label=f"pre-migration-v{old_version}-to-v{SCHEMA_VERSION}")
            initialize_database(str(info.path), info.id, info.name)
        elif info.id == MAIN_ID and created_main_registration:
            configured_password=str(os.environ.get("MELIBILL_INITIAL_ADMIN_PASSWORD") or "").strip()
            initial_password=configured_password or secrets.token_urlsafe(18)
            initialize_database(str(info.path), info.id, info.name, initial_admin_password=initial_password)
            if not configured_password:
                credential_file=DATA_DIR / "initial-admin-password.txt"
                credential_file.write_text(
                    "MyOffice Erstanmeldung\nBenutzer: admin\nPasswort: " + initial_password + "\n\nBitte nach der ersten Anmeldung das Passwort ändern und diese Datei löschen.\n",
                    encoding="utf-8",
                )
                try:
                    credential_file.chmod(0o600)
                except OSError:
                    pass


def list_databases() -> list[DatabaseInfo]:
    con = connect_registry()
    try:
        rows = con.execute("SELECT * FROM databases ORDER BY is_main DESC, created_at ASC").fetchall()
        return [
            DatabaseInfo(
                id=r["id"], name=r["name"], filename=r["filename"],
                is_main=bool(r["is_main"]), created_at=r["created_at"]
            ) for r in rows
        ]
    finally:
        con.close()


def get_database(db_id: str) -> DatabaseInfo | None:
    con = connect_registry()
    try:
        r = con.execute("SELECT * FROM databases WHERE id = ?", (db_id,)).fetchone()
        if not r:
            return None
        return DatabaseInfo(r["id"], r["name"], r["filename"], bool(r["is_main"]), r["created_at"])
    finally:
        con.close()


def slugify(value: str) -> str:
    value = value.strip().lower()
    value = value.replace("ae", "a").replace("oe", "o").replace("ue", "u").replace("ss", "s")
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or "database"


def create_database(name: str, *, admin_password: str | None = None, sample_data: bool = False) -> DatabaseInfo:
    if os.environ.get("MYOFFICE_DESKTOP_MODE") != "local":
        raise ValueError("Neue Programmdatenbanken bitte in MeliDB einrichten und über Datenbankanbindung zuordnen.")
    name = " ".join(name.split()).strip()
    if not name:
        raise ValueError("Bitte einen Datenbanknamen angeben.")
    base = slugify(name)
    con = connect_registry()
    temp_path: Path | None = None
    final_path: Path | None = None
    try:
        con.execute("BEGIN IMMEDIATE")
        db_id = base
        suffix = 2
        while (
            con.execute("SELECT 1 FROM databases WHERE id = ?", (db_id,)).fetchone()
            or (DATABASE_DIR / f"{db_id}.sqlite3").exists()
        ):
            db_id = f"{base}-{suffix}"
            suffix += 1
        filename = f"{db_id}.sqlite3"
        info = DatabaseInfo(db_id, name, filename, False, utc_now())
        final_path = info.path
        temp_path = DATABASE_DIR / f".{filename}.creating-{uuid.uuid4().hex}"
        # New databases must never receive the historic admin/admin default.
        # If no password is supplied by a caller (e.g. low-level tests), create
        # a strong random password rather than a known credential.
        initial_password = str(admin_password or "")
        if not initial_password:
            initial_password = secrets.token_urlsafe(18)
        initialize_database(
            str(temp_path),
            info.id,
            info.name,
            initial_admin_password=initial_password,
        )
        if sample_data:
            from myoffice.desktop.sample_database import populate
            populate(temp_path)
        temp_path.replace(final_path)
        con.execute(
            "INSERT INTO databases(id, name, filename, is_main, created_at) VALUES (?, ?, ?, 0, ?)",
            (info.id, info.name, info.filename, info.created_at),
        )
        con.commit()
    except Exception:
        con.rollback()
        for path in (temp_path, final_path):
            if path and path.exists():
                try:
                    path.unlink()
                except OSError:
                    pass
        raise
    finally:
        con.close()
    return info


def delete_database(db_id: str) -> None:
    raise PermissionError("Zentral verwaltete Datenbanken werden ausschließlich in MeliDB deaktiviert oder gelöscht.")
    info = get_database(db_id)

    # Move the SQLite file out of the live database directory first.  This
    # makes deletion atomic from the application's point of view: if the
    # registry update fails, the file can be moved back into place.
    original_path = info.path
    staged_path = None
    if original_path.exists():
        staged_path = original_path.with_name(f".{original_path.name}.deleting-{uuid.uuid4().hex}")
        original_path.replace(staged_path)

    con = connect_registry()
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute("DELETE FROM databases WHERE id = ? AND is_main = 0", (db_id,))
        if cur.rowcount != 1:
            raise ValueError("Datenbank nicht gefunden oder geschützt.")
        con.commit()
    except Exception:
        con.rollback()
        if staged_path and staged_path.exists() and not original_path.exists():
            staged_path.replace(original_path)
        raise
    finally:
        con.close()

    if staged_path and staged_path.exists():
        staged_path.unlink()


def _schema_version(path: Path) -> int:
    if not path.exists():
        return 0
    con = _melidb.connect(path)
    try:
        row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        return int(row[0]) if row and str(row[0]).isdigit() else 0
    except sqlite3.Error:
        return 0
    finally:
        con.close()


def database_integrity(info: DatabaseInfo) -> str:
    if not info.path.exists():
        return "fehlt"
    con = _melidb.connect(info.path)
    try:
        row = con.execute("PRAGMA integrity_check").fetchone()
        return str(row[0] if row else "unbekannt")
    except sqlite3.Error as exc:
        return f"Fehler: {exc}"
    finally:
        con.close()


def list_backups(db_id: str):
    info=get_database(db_id)
    return _melidb.list_backups(info.path) if info else []


def backup_database(db_id: str, label: str = 'backup'):
    info=get_database(db_id)
    if not info:raise ValueError('Datenbank nicht gefunden.')
    return _melidb.backup_database(info.path)


def restore_database(db_id: str, backup_path: str | Path) -> None:
    info = get_database(db_id)
    if not info:
        raise ValueError("Datenbank nicht gefunden.")
    if info.is_main:
        raise PermissionError("Die Hauptdatenbank kann über die Webverwaltung nicht wiederhergestellt werden.")
    raise PermissionError("Zentrale Sicherungen einschließlich Benutzerverzeichnis bitte über MeliDB wiederherstellen.")
    source = Path(backup_path).resolve()
    if not source.exists() or source.parent != BACKUP_DIR.resolve() or not source.name.startswith(f"{db_id}-"):
        raise ValueError("Das ausgewählte Backup gehört nicht zu dieser Datenbank.")
    # Preserve the current state before replacing it.
    backup_database(db_id, label="before-restore")
    src = _melidb.connect(source)
    dst = _melidb.connect(info.path)
    try:
        src.backup(dst)
        dst.commit()
    finally:
        dst.close(); src.close()
    initialize_database(str(info.path), info.id, info.name)


def database_stats(info: DatabaseInfo) -> dict:
    if not info.path.exists():
        return {"size": 0, "companies": 0, "products": 0, "documents": 0, "users": 0, "schema_version": 0, "integrity": "fehlt", "last_backup": None}
    con = _melidb.connect(info.path)
    try:
        result = {"size": info.path.stat().st_size}
        for key, table in (("companies", "companies"), ("products", "products"), ("documents", "documents"), ("users", "users")):
            result[key] = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        result["schema_version"] = _schema_version(info.path)
        result["integrity"] = database_integrity(info)
        backups = list_backups(info.id)
        result["last_backup"] = datetime.fromtimestamp(backups[0].stat().st_mtime).isoformat(timespec="seconds") if backups else None
        return result
    finally:
        con.close()


# Mindest- und Hoechstwert fuer den Umfang der Testdatengenerierung.
TEST_DATA_MIN_REPEATS = 1
TEST_DATA_MAX_REPEATS = 50


def reset_test_data(db_id: str, seed: int = 42, repeats: int = 1) -> dict:
    raise PermissionError("Testdaten bitte ausschließlich in MeliDB erzeugen.")

def get_settings() -> dict[str, str]:
    con = connect_registry()
    try:
        return {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM settings")}
    finally:
        con.close()


def update_settings(values: dict[str, str]) -> None:
    allowed = {"server_name", "preferred_host", "bind_host", "port", "scheme"}
    con = connect_registry()
    try:
        for key, value in values.items():
            if key in allowed:
                con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, str(value).strip()))
        con.commit()
    finally:
        con.close()



def _system_check_directory_status(path: Path) -> tuple[str, str]:
    if not path.exists():
        return "error", "Verzeichnis fehlt."
    if not path.is_dir():
        return "error", "Pfad ist kein Verzeichnis."
    probe = path / f".systemcheck-{uuid.uuid4().hex}.tmp"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return "ok", "Verzeichnis ist vorhanden und schreibbar."
    except Exception as exc:
        try:
            probe.unlink(missing_ok=True)
        except Exception:
            pass
        return "error", f"Verzeichnis ist nicht schreibbar: {exc}"



def _system_check_scalar(con: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    row = con.execute(sql, params).fetchone()
    return int(row[0] if row else 0)


def _system_check_active_user_managers(con: sqlite3.Connection) -> int:
    rows = con.execute(
        """SELECT u.id,r.permissions_json
           FROM users u JOIN roles r ON r.name=u.role
           WHERE u.active=1 AND r.active=1"""
    ).fetchall()
    managers = 0
    for row in rows:
        try:
            permissions = json.loads(row[1] or "[]")
        except Exception:
            permissions = []
        if "users.manage" in permissions:
            managers += 1
    return managers


def _system_check_business_consistency(con: sqlite3.Connection, tables: set[str]) -> list[tuple[str, str, str, str]]:
    """Return additional logical consistency checks for ERP data."""
    checks: list[tuple[str, str, str, str]] = []

    if {"users", "roles"} <= tables:
        managers = _system_check_active_user_managers(con)
        checks.append((
            "Benutzerverwaltungszugang",
            "ok" if managers else "error",
            f"{managers} aktive Benutzer mit users.manage",
            "db_user_management_access",
        ))

    if "products" in tables:
        bad_stock = _system_check_scalar(
            con,
            "SELECT COUNT(*) FROM products WHERE stock < 0 OR reserved < 0 OR stock < reserved",
        )
        checks.append((
            "Bestandskonsistenz",
            "ok" if bad_stock == 0 else "error",
            "keine negativen oder ueberreservierten Produkte" if bad_stock == 0 else f"{bad_stock} Produkt(e) mit ungueltigem Bestand",
            "db_stock_consistency",
        ))

    if "documents" in tables:
        archived_without_date = _system_check_scalar(
            con,
            "SELECT COUNT(*) FROM documents WHERE archived=1 AND (archived_at IS NULL OR TRIM(archived_at)='')",
        )
        checks.append((
            "Archivstatus",
            "ok" if archived_without_date == 0 else "error",
            "alle archivierten Belege haben ein Archivdatum" if archived_without_date == 0 else f"{archived_without_date} archivierte Beleg(e) ohne Archivdatum",
            "db_archive_status",
        ))

    if "attachments" in tables:
        invalid_attachment_types = _system_check_scalar(
            con,
            "SELECT COUNT(*) FROM attachments WHERE entity_type NOT IN ('company','product','order','delivery','document')",
        )
        orphaned_attachments = 0
        if "companies" in tables:
            orphaned_attachments += _system_check_scalar(
                con,
                "SELECT COUNT(*) FROM attachments a WHERE a.entity_type='company' AND NOT EXISTS (SELECT 1 FROM companies c WHERE c.id=a.entity_id)",
            )
        if "products" in tables:
            orphaned_attachments += _system_check_scalar(
                con,
                "SELECT COUNT(*) FROM attachments a WHERE a.entity_type='product' AND NOT EXISTS (SELECT 1 FROM products p WHERE p.id=a.entity_id)",
            )
        if "orders" in tables:
            orphaned_attachments += _system_check_scalar(
                con,
                "SELECT COUNT(*) FROM attachments a WHERE a.entity_type='order' AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.id=a.entity_id)",
            )
        if "deliveries" in tables:
            orphaned_attachments += _system_check_scalar(
                con,
                "SELECT COUNT(*) FROM attachments a WHERE a.entity_type='delivery' AND NOT EXISTS (SELECT 1 FROM deliveries d WHERE d.id=a.entity_id)",
            )
        if "documents" in tables:
            orphaned_attachments += _system_check_scalar(
                con,
                "SELECT COUNT(*) FROM attachments a WHERE a.entity_type='document' AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.id=a.entity_id)",
            )
        attachment_errors = invalid_attachment_types + orphaned_attachments
        checks.append((
            "Anhangsziele",
            "ok" if attachment_errors == 0 else "error",
            "alle Anhaenge zeigen auf vorhandene Objekte" if attachment_errors == 0 else f"{invalid_attachment_types} unbekannte Typ(en), {orphaned_attachments} verwaiste Anhaenge",
            "db_attachment_targets",
        ))

    if {"document_source_links", "documents"} <= tables:
        invalid_link_types = _system_check_scalar(
            con,
            "SELECT COUNT(*) FROM document_source_links WHERE link_type NOT IN ('invoice_source')",
        )
        orphaned_links = _system_check_scalar(
            con,
            """SELECT COUNT(*) FROM document_source_links l
               WHERE NOT EXISTS (SELECT 1 FROM documents d WHERE d.id=l.document_id)
                  OR NOT EXISTS (SELECT 1 FROM documents s WHERE s.id=l.source_document_id)""",
        )
        invalid_pairs = _system_check_scalar(
            con,
            """SELECT COUNT(*) FROM document_source_links l
               JOIN documents d ON d.id=l.document_id
               JOIN documents s ON s.id=l.source_document_id
               WHERE l.link_type='invoice_source' AND (
                   d.type<>'Rechnung' OR s.type<>'Lieferschein'
                   OR COALESCE(d.company_id,-1)<>COALESCE(s.company_id,-1)
                   OR COALESCE(d.delivery_id,-1)<>COALESCE(s.delivery_id,-1)
               )""",
        )
        duplicate_sources = _system_check_scalar(
            con,
            """SELECT COUNT(*) FROM (
                   SELECT source_document_id FROM document_source_links
                   WHERE link_type='invoice_source'
                   GROUP BY source_document_id HAVING COUNT(*)>1
               )""",
        )
        link_errors = invalid_link_types + orphaned_links + invalid_pairs + duplicate_sources
        checks.append((
            "Belegquellen",
            "ok" if link_errors == 0 else "error",
            "alle Belegquellen sind eindeutig und fachlich passend" if link_errors == 0
            else f"{invalid_link_types} unbekannte Typ(en), {orphaned_links} verwaiste, {invalid_pairs} unpassende, {duplicate_sources} doppelt berechnete Quelle(n)",
            "db_document_source_links",
        ))

    default_checks = (
        ("tax_rates", "Standard-Steuersatz", "db_default_tax_rate"),
        ("payment_terms", "Standard-Zahlungsbedingung", "db_default_payment_term"),
    )
    for table, label, code in default_checks:
        if table not in tables:
            continue
        total = _system_check_scalar(con, f"SELECT COUNT(*) FROM {table} WHERE is_default=1")
        active = _system_check_scalar(con, f"SELECT COUNT(*) FROM {table} WHERE is_default=1 AND active=1")
        if total == 1 and active == 1:
            status = "ok"
            details = "genau ein aktiver Standard"
        elif total == 0:
            status = "warning"
            details = "kein Standard gesetzt"
        elif active == 0:
            status = "error"
            details = "Standard ist inaktiv"
        else:
            status = "error"
            details = f"{total} Standards gesetzt"
        checks.append((label, status, details, code))

    if "document_presets" in tables:
        defaults = con.execute(
            """SELECT applies_to,COUNT(*) AS total,SUM(CASE WHEN active=1 THEN 1 ELSE 0 END) AS active
               FROM document_presets WHERE is_default=1 GROUP BY applies_to ORDER BY applies_to"""
        ).fetchall()
        if not defaults:
            status = "warning"
            details = "kein Standard gesetzt"
        else:
            broken = [row for row in defaults if int(row[1] or 0) != 1 or int(row[2] or 0) != 1]
            if broken:
                status = "error"
                details = ", ".join(f"{row[0]}: {row[1]} Standards / {row[2]} aktiv" for row in broken)
            else:
                status = "ok"
                details = f"{len(defaults)} aktive Standard-Presets, jeweils eindeutig pro Belegtyp"
        checks.append(("Standard-Belegpreset", status, details, "db_default_document_preset"))

    return checks

def run_system_check() -> dict:
    """Run a non-destructive server health and consistency check."""
    checked_at = utc_now()
    items: list[dict] = []
    database_reports: list[dict] = []

    def add(category: str, label: str, status: str, details: str = "", *, code: str = "", database_id: str = "") -> dict:
        item = {
            "category": category,
            "label": label,
            "status": status,
            "details": details,
            "code": code or label.lower().replace(" ", "_"),
            "database_id": database_id,
        }
        items.append(item)
        return item

    for label, path in (
        ("Server-Datenverzeichnis", DATA_DIR),
        
        ("Backupverzeichnis", BACKUP_DIR),
    ):
        status, details = _system_check_directory_status(path)
        add("Dateisystem", label, status, details, code=f"path_{path.name or 'data'}")

    try:
        if not REGISTRY_PATH.exists():
            add("Server-Registry", "Registry-Datei", "error", "Die Server-Registry fehlt.", code="registry_exists")
        else:
            con = connect_registry()
            try:
                integrity = con.execute("PRAGMA integrity_check").fetchone()
                integrity_text = str(integrity[0] if integrity else "unbekannt")
                add(
                    "Server-Registry",
                    "Registry-Integritaet",
                    "ok" if integrity_text == "ok" else "error",
                    integrity_text,
                    code="registry_integrity",
                )
                db_count = con.execute("SELECT COUNT(*) FROM databases").fetchone()[0]
                add("Server-Registry", "Registrierte Datenbanken", "ok" if db_count else "warning", f"{db_count} Datenbank(en) registriert.", code="registry_database_count")
            finally:
                con.close()
    except Exception as exc:
        add("Server-Registry", "Registry-Zugriff", "error", str(exc), code="registry_access")

    try:
        databases = list_databases()
    except Exception as exc:
        databases = []
        add("Datenbanken", "Datenbankliste", "error", str(exc), code="database_list")

    if not databases:
        add("Datenbanken", "Datenbankliste", "warning", "Es ist keine Datenbank registriert.", code="database_empty")

    required_tables = {
        "meta", "melidb_profiles", "roles", "companies", "products", "orders", "order_items", "deliveries", "delivery_items",
        "documents", "document_items", "payments", "document_outputs", "audit_log", "api_sessions",
    }
    if os.environ.get("MYOFFICE_DESKTOP_MODE") == "local":
        required_tables.discard("melidb_profiles")
        required_tables.add("users")
    for info in databases:
        report = {"id": info.id, "name": info.name, "is_main": info.is_main, "checks": []}
        database_reports.append(report)

        def add_db(label: str, status: str, details: str, code: str) -> None:
            item = add("Datenbank", label, status, details, code=code, database_id=info.id)
            report["checks"].append(item)

        if not info.path.exists():
            add_db("Datei vorhanden", "error", f"{info.path.name} fehlt.", "db_file_exists")
            continue
        if not info.path.is_file():
            add_db("Datei vorhanden", "error", f"{info.path.name} ist keine Datei.", "db_file_is_file")
            continue
        add_db("Datei vorhanden", "ok", f"{info.path.name} ({info.path.stat().st_size} Bytes)", "db_file_exists")

        con = _melidb.connect(info.path)
        try:
            integrity = con.execute("PRAGMA integrity_check").fetchone()
            integrity_text = str(integrity[0] if integrity else "unbekannt")
            add_db("SQLite-Integritaet", "ok" if integrity_text == "ok" else "error", integrity_text, "db_integrity")

            foreign_rows = con.execute("PRAGMA foreign_key_check").fetchall()
            add_db("Fremdschluessel", "ok" if not foreign_rows else "error", "keine Fehler" if not foreign_rows else f"{len(foreign_rows)} Fehler", "db_foreign_keys")

            # Schreibsperre testen: deckt einen zweiten Serverprozess auf denselben
            # Dateien sowie nicht beschreibbare Laufwerke auf.
            try:
                con.execute("BEGIN IMMEDIATE")
                con.execute("ROLLBACK")
                add_db("Schreibzugriff", "ok", "Datenbank ist schreibbar und nicht gesperrt.", "db_write_lock")
            except sqlite3.OperationalError as exc:
                try:
                    con.execute("ROLLBACK")
                except Exception:
                    pass
                hint = str(exc).lower()
                if "lock" in hint or "busy" in hint:
                    details = "Datenbank ist gesperrt - laeuft ein zweiter Serverprozess auf denselben Dateien?"
                elif "readonly" in hint:
                    details = "Datenbankdatei ist schreibgeschuetzt."
                else:
                    details = f"Schreibzugriff nicht moeglich: {exc}"
                add_db("Schreibzugriff", "error", details, "db_write_lock")

            table_rows = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            tables = {str(row[0]) for row in table_rows}
            missing = sorted(required_tables - tables)
            add_db("Pflichttabellen", "ok" if not missing else "error", "vollstaendig" if not missing else ", ".join(missing), "db_required_tables")

            try:
                row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
                version = int(row[0]) if row and str(row[0]).isdigit() else 0
            except Exception:
                version = 0
            if version == SCHEMA_VERSION:
                schema_status = "ok"
                schema_details = f"v{version}"
            elif version and version < SCHEMA_VERSION:
                schema_status = "warning"
                schema_details = f"v{version}, erwartet v{SCHEMA_VERSION}; Migration beim Start ausfuehren."
            else:
                schema_status = "error"
                schema_details = f"ungueltig ({version}), erwartet v{SCHEMA_VERSION}"
            add_db("Schema-Version", schema_status, schema_details, "db_schema_version")

            try:
                active_admins = con.execute("SELECT COUNT(*) FROM users WHERE active=1 AND role='Administrator'").fetchone()[0]
                add_db("Aktiver Administrator", "ok" if active_admins else "warning", f"{active_admins} aktive Administrator(en)", "db_active_admin")
            except Exception as exc:
                add_db("Aktiver Administrator", "error", str(exc), "db_active_admin")

            try:
                for label, status, details, code in _system_check_business_consistency(con, tables):
                    add_db(label, status, details, code)
            except Exception as exc:
                add_db("Datenkonsistenz", "error", str(exc), "db_business_consistency")
        except Exception as exc:
            add_db("Datenbankzugriff", "error", str(exc), "db_access")
        finally:
            con.close()

        try:
            backups = list_backups(info.id)
            add_db("Backups", "ok" if backups else "warning", f"{len(backups)} Backup(s) vorhanden.", "db_backups")
        except Exception as exc:
            add_db("Backups", "error", str(exc), "db_backups")

    summary = {
        "ok": sum(1 for item in items if item["status"] == "ok"),
        "warning": sum(1 for item in items if item["status"] == "warning"),
        "error": sum(1 for item in items if item["status"] == "error"),
    }
    overall = "error" if summary["error"] else ("warning" if summary["warning"] else "ok")
    return {
        "ok": overall != "error",
        "status": overall,
        "checked_at": checked_at,
        "schema_version": SCHEMA_VERSION,
        "summary": summary,
        "items": items,
        "databases": database_reports,
        "paths": {
            "data_dir": str(DATA_DIR),
            "database_dir": str(DATABASE_DIR),
            "backup_dir": str(BACKUP_DIR),
            "registry": str(REGISTRY_PATH),
        },
    }
