"""
FindTrack AI - database setup: check connection, create the database if
needed, import database/findtrack.sql (and optionally seed_demo.sql).
Works with XAMPP MariaDB / MySQL through PyMySQL.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python-ai"))  # reuse the .env loader

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / "config" / ".env", override=False)
except ImportError:
    print("ERROR: python-dotenv missing (run install.bat first)", file=sys.stderr)
    sys.exit(2)

import pymysql  # noqa: E402


def connect_no_db():
    return pymysql.connect(
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ.get("DB_USER", "root"),
        password=os.environ.get("DB_PASSWORD", ""),
        charset="utf8mb4",
        autocommit=True,
        connect_timeout=8,
    )


def run_sql_file(conn, path: Path) -> int:
    """Execute a .sql file that contains no DELIMITER blocks (our schema)."""
    # Drop comment-only lines BEFORE splitting on ';' - a ';' inside a comment
    # (e.g. "installer; CHANGE THE PASSWORD!") would otherwise split a
    # statement into an invalid chunk and make the whole import fail.
    sql_lines = [
        line for line in path.read_text(encoding="utf-8").splitlines()
        if not line.strip().startswith("--")
    ]
    sql = "\n".join(sql_lines)
    statements = []
    current = []
    in_string = None
    for char in sql:
        if in_string:
            current.append(char)
            if char == in_string:
                in_string = None
            continue
        if char in ("'", '"'):
            in_string = char
            current.append(char)
        elif char == ";":
            statements.append("".join(current))
            current = []
        else:
            current.append(char)
    if "".join(current).strip():
        statements.append("".join(current))

    executed = 0
    with conn.cursor() as cur:
        for stmt in statements:
            clean = stmt.strip()
            if not clean or clean.startswith("--"):
                # skip comment-only chunks but keep "USE findtrack" style lines
                body = "\n".join(l for l in clean.splitlines() if not l.strip().startswith("--")).strip()
                if not body:
                    continue
            try:
                cur.execute(clean)
                executed += 1
            except pymysql.MySQLError as exc:
                raise RuntimeError(f"SQL failed in {path.name}: {exc}\nStatement: {clean[:200]}") from exc
    return executed


def main() -> int:
    sql_file = ROOT / "database" / "findtrack.sql"
    seed_file = ROOT / "database" / "seed_demo.sql"
    import_demo = "--with-demo" in sys.argv

    if not sql_file.exists():
        print(f"ERROR: {sql_file} is missing", file=sys.stderr)
        return 1

    print(f"Connecting to MySQL at {os.environ.get('DB_HOST', '127.0.0.1')}:"
          f"{os.environ.get('DB_PORT', '3306')} as {os.environ.get('DB_USER', 'root')} ...")
    try:
        conn = connect_no_db()
    except pymysql.MySQLError as exc:
        print("DB_CONNECT_FAILED:", exc, file=sys.stderr)
        print("Start MySQL from the XAMPP Control Panel, then re-run install.bat.", file=sys.stderr)
        return 3

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION()")
            version = cur.fetchone()[0]
        print(f"MySQL/MariaDB server version: {version}")

        # create database if needed (the schema file also does this)
        dbname = os.environ.get("DB_NAME", "findtrack")
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{dbname}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            cur.execute(f"SHOW TABLES FROM `{dbname}` LIKE 'users'")
            exists = cur.fetchone()

        if exists:
            print(f"SCHEMA_ALREADY_IMPORTED: tables exist in '{dbname}' - skipping schema import")
            # V1 database? Apply the V2 migration (idempotent on MariaDB).
            migration = ROOT / "database" / "migration_v2.sql"
            with conn.cursor() as cur:
                cur.execute(f"SHOW COLUMNS FROM `{dbname}`.missing_person_cases LIKE 'is_public'")
                has_v2 = cur.fetchone()
            if not has_v2 and migration.exists():
                conn.select_db(dbname)
                try:
                    n = run_sql_file(conn, migration)
                    print(f"MIGRATION_V2_APPLIED: {n} statements from {migration.name}")
                except RuntimeError as exc:
                    print(f"WARNING: migration_v2 failed - run it manually. Detail: {exc}", file=sys.stderr)
            elif has_v2:
                print("SCHEMA_V2_ALREADY_CURRENT")
        else:
            n = run_sql_file(conn, sql_file)
            print(f"SCHEMA_IMPORTED: {n} statements from {sql_file.name}")

        # verify
        conn.select_db(dbname)
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = %s", (dbname,))
            tables = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM users")
            users = cur.fetchone()[0]
        print(f"TABLES={tables} USERS={users}")
        if tables < 22:
            print("WARNING: fewer than 22 tables found - schema import may be incomplete.", file=sys.stderr)

        if import_demo:
            with conn.cursor() as cur:
                cur.execute(f"SELECT COUNT(*) FROM `{dbname}`.missing_person_cases WHERE case_code = 'FT-DEMO-0001'")
                if cur.fetchone()[0]:
                    print("DEMO_ALREADY_IMPORTED")
                else:
                    n = run_sql_file(conn, seed_file)
                    print(f"DEMO_IMPORTED: {n} statements (fictional demo data)")

        print("DB_OK")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
