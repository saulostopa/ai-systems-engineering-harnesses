"""Read-only fingerprint of the harness databases, to prove an index survived a change.

For each database: rows per table and SHA-256 digests of the parts that keep the
embeddings valid. Digests are computed in PostgreSQL over sorted lines with the
"C" collation, so they do not depend on the server's locale.

    uv run --extra postgres python scripts/fingerprint.py --out ~/harness-backups/fingerprint.json
    uv run --extra postgres python scripts/fingerprint.py --compare ~/harness-backups/fingerprint.json

Without `--database`, every database on the server of DATABASE_URL that has a
`schema_migrations` table is read. With `--compare`, it exits with 1 when a digest
or a row count differs; the `queries` table grows with normal use and is shown only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adk_rag_postgres_harness.store import _require_psycopg, database_url  # noqa: E402

# Rows written by use, not by indexing: they change between two fingerprints.
USAGE_TABLES = frozenset({"queries"})

# Each digest is the SHA-256 of these lines, sorted and joined by newlines.
DIGESTS = {
    "embedding_keys": "SELECT content_hash || E'\\t' || model FROM embeddings",
    "embedding_vectors": "SELECT content_hash || E'\\t' || model || E'\\t' || embedding::text FROM embeddings",
    "files": """
        SELECT p.name || E'\\t' || f.path || E'\\t' || f.content_hash || E'\\t' || f.chunker_version
        FROM files f JOIN projects p ON p.id = f.project_id
    """,
    "chunks": """
        SELECT concat_ws(E'\\t', p.name, f.path, c.start_line, c.end_line, c.kind, c.name, c.collection,
                         c.content_hash, encode(sha256(convert_to(c.search_text, 'UTF8')), 'hex'))
        FROM chunks c JOIN files f ON f.id = c.file_id JOIN projects p ON p.id = c.project_id
    """,
    "memories": """
        SELECT concat_ws(E'\\t', p.name, m.id, m.content_hash, encode(sha256(convert_to(m.search_text, 'UTF8')), 'hex'))
        FROM memories m JOIN projects p ON p.id = m.project_id
    """,
    "projects": "SELECT name || E'\\t' || root FROM projects",
    "migrations": "SELECT name FROM schema_migrations",
}


def _connect(url: str):
    psycopg = _require_psycopg()
    conn = psycopg.connect(url, row_factory=psycopg.rows.dict_row, options="-c default_transaction_read_only=on")
    conn.read_only = True
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    return conn


def _with_database(url: str, name: str) -> str:
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    return make_conninfo(**{**conninfo_to_dict(url), "dbname": name})


def harness_databases(server_url: str) -> list[str]:
    """Databases on this server that the harness migrated."""

    with _connect(server_url) as conn:
        names = [row["datname"] for row in conn.execute(
            "SELECT datname FROM pg_database WHERE datallowconn AND NOT datistemplate ORDER BY datname"
        )]
    found = []
    for name in names:
        with _connect(_with_database(server_url, name)) as conn:
            if conn.execute("SELECT to_regclass('public.schema_migrations') IS NOT NULL AS ok").fetchone()["ok"]:
                found.append(name)
    return found


def fingerprint(url: str) -> dict:
    with _connect(url) as conn:
        tables = [row["tablename"] for row in conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
        )]
        counts = {
            table: conn.execute(f'SELECT count(*) AS n FROM public."{table}"').fetchone()["n"] for table in tables
        }
        digests = {}
        for name, lines in DIGESTS.items():
            row = conn.execute(f"""
                SELECT count(*) AS n,
                       encode(sha256(convert_to(coalesce(string_agg(line, E'\\n' ORDER BY line COLLATE "C"), ''),
                                                'UTF8')), 'hex') AS sha256
                FROM ({lines}) AS t(line)
            """).fetchone()
            digests[name] = {"lines": row["n"], "sha256": row["sha256"]}
        models = {row["model"]: row["n"] for row in conn.execute(
            "SELECT model, count(*) AS n FROM embeddings GROUP BY model ORDER BY model"
        )}
        projects = [dict(row) for row in conn.execute("SELECT name, root FROM projects ORDER BY name")]
        database = conn.execute("SELECT current_database() AS name").fetchone()["name"]
    return {
        "database": database,
        "tables": counts,
        "embedding_models": models,
        "projects": projects,
        "digests": digests,
    }


def compare(baseline: dict, current: dict) -> list[str]:
    """Differences that matter; an empty list means the index is the same."""

    problems = []
    for name in sorted(set(baseline) | set(current)):
        if name not in current:
            problems.append(f"{name}: missing now")
            continue
        if name not in baseline:
            problems.append(f"{name}: not in the baseline")
            continue
        old, new = baseline[name], current[name]
        for table in sorted(set(old["tables"]) | set(new["tables"])):
            before, after = old["tables"].get(table), new["tables"].get(table)
            if before != after and table not in USAGE_TABLES:
                problems.append(f"{name}.{table}: {before} rows, now {after}")
        for digest in sorted(set(old["digests"]) | set(new["digests"])):
            if old["digests"].get(digest) != new["digests"].get(digest):
                problems.append(f"{name}: {digest} digest differs")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", default=None, help="any database URL on the server; defaults to DATABASE_URL")
    parser.add_argument("--database", action="append", help="a database to read; repeat it; defaults to all")
    parser.add_argument("--out", help="write the fingerprint as JSON")
    parser.add_argument("--compare", help="a fingerprint JSON to compare with")
    args = parser.parse_args()

    server = args.server or database_url()
    names = args.database or harness_databases(server)
    current = {name: fingerprint(_with_database(server, name)) for name in names}
    for name, result in current.items():
        tables = ", ".join(f"{table} {count}" for table, count in result["tables"].items())
        print(f"{name}: {tables}")
        for digest, value in result["digests"].items():
            print(f"  {digest:<18} {value['sha256'][:16]}  ({value['lines']} lines)")
    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(current, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"written to {out}")
    if args.compare:
        baseline = json.loads(Path(args.compare).expanduser().read_text(encoding="utf-8"))
        if args.database:
            baseline = {name: value for name, value in baseline.items() if name in args.database}
        problems = compare(baseline, current)
        for problem in problems:
            print(f"DIFFERS {problem}")
        if problems:
            raise SystemExit(1)
        print(f"same as {args.compare}: {', '.join(sorted(current))}")


if __name__ == "__main__":
    main()
