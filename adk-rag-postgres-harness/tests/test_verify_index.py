"""verify-index and the fingerprint against a real PostgreSQL; skipped when it is down."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from adk_rag_postgres_harness.embeddings import EMBED_DIM  # noqa: E402
from adk_rag_postgres_harness.ingest import sync  # noqa: E402
from adk_rag_postgres_harness.store import PostgresStore, database_url  # noqa: E402
from adk_rag_postgres_harness.verify import verify_index  # noqa: E402
from rag_harness.embeddings import NGramEmbedder  # noqa: E402

try:
    import psycopg
except ImportError:
    psycopg = None

_spec = importlib.util.spec_from_file_location("fingerprint", ROOT / "scripts" / "fingerprint.py")
fingerprint = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fingerprint)


class TestEmbedder(NGramEmbedder):
    def __init__(self) -> None:
        super().__init__(dim=EMBED_DIM)
        self.model_id = "test:a"


def _database_available() -> bool:
    if psycopg is None:
        return False
    try:
        with psycopg.connect(database_url(), connect_timeout=2):
            return True
    except psycopg.OperationalError:
        return False


@unittest.skipUnless(_database_available(), "PostgreSQL is not running: docker compose up -d postgres")
class VerifyIndexTests(unittest.TestCase):
    def setUp(self):
        self.database = f"harness_test_{uuid.uuid4().hex[:12]}"
        with psycopg.connect(database_url(), autocommit=True) as conn:
            conn.execute(f'CREATE DATABASE "{self.database}"')
        self.url = urlunsplit(urlsplit(database_url())._replace(path=f"/{self.database}"))
        self.store = PostgresStore(self.url)
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name) / "shop"
        self._write("src/login.ts", "import { check } from './check';\n\nexport function handleLogin(user) {\n  return check(user);\n}\n")
        self._write("src/check.py", '"""Checks."""\n\n\ndef check(user):\n    return bool(user)\n')
        self._write("docs/guide.md", "# Guia\n\nComo o login funciona.\n")
        sync(str(self.repo), "shop", embedder=TestEmbedder(), store=self.store)

    def tearDown(self):
        self.temp.cleanup()
        with psycopg.connect(database_url(), autocommit=True) as conn:
            conn.execute(f'DROP DATABASE "{self.database}" WITH (FORCE)')

    def _write(self, relative: str, content: str) -> None:
        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def _execute(self, sql: str, *params) -> None:
        with psycopg.connect(self.url, autocommit=True) as conn:
            conn.execute(sql, params)

    def test_a_fresh_index_matches(self):
        report = verify_index("shop", self.store)
        self.assertTrue(report.ok, report.differences)
        self.assertEqual((report.files, report.checked, report.skipped), (3, 3, []))
        self.assertGreater(report.chunks, 0)
        self.assertEqual(report.vectors, {"test:a": (report.vectors["test:a"][1],) * 2})

    def test_a_file_changed_on_disk_is_skipped_not_reported(self):
        self._write("src/check.py", '"""Checks."""\n\n\ndef check(user):\n    return user is not None\n')
        report = verify_index("shop", self.store)
        self.assertTrue(report.ok)
        self.assertEqual(report.skipped, [("src/check.py", "changed on disk since indexing")])
        self.assertEqual(report.checked, 2)

    def test_a_missing_file_is_skipped(self):
        (self.repo / "docs/guide.md").unlink()
        self.assertEqual(verify_index("shop", self.store).skipped, [("docs/guide.md", "missing on disk")])

    def test_a_different_chunk_hash_is_a_difference(self):
        self._execute(
            "UPDATE chunks SET content_hash = 'feedface' || substr(content_hash, 9) "
            "WHERE id = (SELECT min(c.id) FROM chunks c JOIN files f ON f.id = c.file_id WHERE f.path = 'src/check.py')"
        )
        report = verify_index("shop", self.store)
        self.assertFalse(report.ok)
        self.assertEqual(len(report.differences), 1)
        path, difference = report.differences[0]
        self.assertEqual(path, "src/check.py")
        self.assertIn("content_hash feedface", difference)

    def test_a_changed_search_text_is_a_difference(self):
        self._execute("UPDATE chunks SET search_text = search_text || ' extra' WHERE kind = 'lines'")
        report = verify_index("shop", self.store)
        self.assertEqual([path for path, _ in report.differences], ["docs/guide.md"])
        self.assertIn("search_text", report.differences[0][1])

    def test_a_chunker_that_splits_differently_is_a_difference(self):
        with mock.patch("rag_harness.chunker._chunk_lines.__defaults__", (1, 0)):
            report = verify_index("shop", self.store)
        self.assertEqual([path for path, _ in report.differences], ["docs/guide.md"])
        self.assertIn("chunks indexed", report.differences[0][1])

    def test_an_older_chunker_version_is_skipped(self):
        self._execute("UPDATE files SET chunker_version = 1 WHERE path = 'src/login.ts'")
        report = verify_index("shop", self.store)
        self.assertTrue(report.ok)
        self.assertEqual([path for path, _ in report.skipped], ["src/login.ts"])

    def test_missing_vectors_are_counted(self):
        self._execute("DELETE FROM embeddings WHERE content_hash IN (SELECT min(content_hash) FROM chunks)")
        covered, total = verify_index("shop", self.store).vectors["test:a"]
        self.assertEqual(covered, total - 1)

    def test_an_unknown_project_lists_the_indexed_ones(self):
        with self.assertRaisesRegex(ValueError, "it holds: shop"):
            verify_index("nope", self.store)

    def test_verify_writes_nothing(self):
        before = fingerprint.fingerprint(self.url)
        verify_index("shop", self.store)
        self.assertEqual(fingerprint.fingerprint(self.url), before)

    def test_the_fingerprint_reports_what_changed(self):
        before = {"db": fingerprint.fingerprint(self.url)}
        self._execute("INSERT INTO queries (project_id, entry, tool, query, results, latency_ms) "
                      "SELECT id, 'cli', 'search', 'login', '[]', 1 FROM projects")
        self.assertEqual(fingerprint.compare(before, {"db": fingerprint.fingerprint(self.url)}), [])
        self._execute("DELETE FROM embeddings WHERE content_hash IN (SELECT min(content_hash) FROM embeddings)")
        problems = fingerprint.compare(before, {"db": fingerprint.fingerprint(self.url)})
        self.assertIn("db: embedding_keys digest differs", problems)
        self.assertTrue(any(problem.startswith("db.embeddings: ") for problem in problems), problems)

    def test_the_fingerprint_connection_is_read_only(self):
        with fingerprint._connect(self.url) as conn, self.assertRaises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("CREATE TABLE probe (x int)")


if __name__ == "__main__":
    unittest.main()
