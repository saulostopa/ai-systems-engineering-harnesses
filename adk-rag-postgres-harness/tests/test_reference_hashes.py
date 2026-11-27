"""Reference values that keep the vectors already in PostgreSQL valid.

Vectors are cached by `(content_hash, model)`. If chunking, the full-text input,
the query text or the model id changes, existing databases need a planned reindex.
These tests fail first. The expected values were produced by the code that built
the current indexes; regenerate them only in a change that plans a reindex:

    uv run --extra postgres python tests/test_reference_hashes.py --write
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from adk_rag_postgres_harness.code_chunks import CHUNKER_VERSION  # noqa: E402
from adk_rag_postgres_harness.embeddings import (  # noqa: E402
    DEFAULT_EMBED_MODEL,
    EMBED_DIM,
    embed_query,
    embed_texts,
    embedder_id,
    memory_embedder,
)
from adk_rag_postgres_harness.ingest import _inspect, _read_file  # noqa: E402
from adk_rag_postgres_harness.store import search_text, vector_literal  # noqa: E402
from rag_harness.embeddings import OllamaEmbedder  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "reference"
EXPECTED = ROOT / "tests" / "fixtures" / "reference_hashes.json"
MODEL_ID = "ollama:qwen3-embedding:4b"
QUERY = "onde o frete é calculado?"
QUERY_SENT = (
    "Instruct: Given a code search query, retrieve the code or documentation that answers it\n"
    "Query: onde o frete é calculado?"
)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def indexed_rows() -> dict:
    """What `sync` would write for each fixture: file hash, collection and chunk keys."""

    rows = {}
    for path in sorted(FIXTURES.iterdir()):
        if path.name.startswith("."):
            continue
        digest, reason = _inspect(FIXTURES, str(path))
        if reason:
            raise AssertionError(f"{path.name} would not be indexed: {reason}")
        file = _read_file(FIXTURES, str(path), digest)
        rows[file.path] = {
            "content_hash": file.content_hash,
            "collection": file.collection,
            "language": file.language,
            "chunker_version": file.chunker_version,
            "chunks": [
                [
                    chunk.kind, chunk.name, chunk.start_line, chunk.end_line, chunk.content_hash,
                    _sha256(search_text(file.path, chunk.content)),
                ]
                for chunk in file.chunks
            ],
        }
    return rows


class RecordingEmbedder:
    """Stands in for the model: records what it is sent, returns a fixed vector.

    Qwen3 4B returns 2,560 dimensions. The first 1,024 have a norm of 16, so a cut
    followed by normalization gives exactly 0.03125; the rest would change it.
    """

    model_id = MODEL_ID

    def __init__(self) -> None:
        self.sent: list[str] = []

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        self.sent.extend(texts)
        return [[0.5] * 1024 + [7.0] * 1536 for _ in texts]


class ChunkReferenceTests(unittest.TestCase):
    maxDiff = None

    def test_fixtures_chunk_to_the_reference_hashes(self):
        expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
        current = indexed_rows()
        self.assertEqual(sorted(current), sorted(expected), "a fixture was added or removed")
        for path, row in expected.items():
            with self.subTest(path=path):
                self.assertEqual(current[path]["content_hash"], row["content_hash"], "the fixture file itself changed")
                self.assertEqual(current[path], row)

    def test_fixtures_cover_code_and_docs(self):
        expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
        self.assertEqual({row["collection"] for row in expected.values()}, {"code", "docs"})
        kinds = {chunk[0] for row in expected.values() for chunk in row["chunks"]}
        self.assertTrue({"module", "function", "class", "method", "lines", "component", "hook"} <= kinds, kinds)

    def test_chunker_version(self):
        self.assertEqual(CHUNKER_VERSION, 2)

    def test_search_text(self):
        self.assertEqual(
            search_text("src/a.ts", "handleLogin()"),
            "src/a.ts handleLogin() src a ts handlelogin handle login",
        )


class EmbeddingReferenceTests(unittest.TestCase):
    def test_default_embedder_id(self):
        clean = {key: value for key, value in os.environ.items()
                 if key not in ("HARNESS_EMBED_PROVIDER", "HARNESS_EMBED_MODEL")}
        with mock.patch.dict(os.environ, clean, clear=True):
            self.assertEqual(embedder_id(memory_embedder()), MODEL_ID)
        self.assertEqual(DEFAULT_EMBED_MODEL, "qwen3-embedding:4b")
        self.assertEqual(embedder_id(OllamaEmbedder(model="qwen3-embedding:4b")), MODEL_ID)

    def test_query_text_sent_to_the_model(self):
        embedder = RecordingEmbedder()
        vector = embed_query(embedder, QUERY)
        self.assertEqual(embedder.sent, [QUERY_SENT])
        self.assertEqual(EMBED_DIM, 1024)
        self.assertEqual(vector, [0.03125] * 1024)
        self.assertEqual(vector_literal(vector[:2]), "[0.03125,0.03125]")

    def test_documents_are_sent_without_the_instruction(self):
        embedder = RecordingEmbedder()
        embed_texts(embedder, ["def subtotal(items): ..."])
        self.assertEqual(embedder.sent, ["def subtotal(items): ..."])


class StorageReferenceTests(unittest.TestCase):
    def test_migration_names(self):
        self.assertEqual(
            sorted(path.name for path in (ROOT / "migrations").glob("*.sql")),
            ["001_initial.sql", "002_symbols_and_imports.sql", "003_memories.sql", "004_queries.sql"],
        )

    def test_compose_keeps_the_volume_name_in_any_folder(self):
        # The volume is `<project>_postgres_data`: a fixed project name keeps it
        # `adk-rag-postgres-harness_postgres_data` wherever the file lives.
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertRegex(compose, r"(?m)^name: adk-rag-postgres-harness$")
        self.assertRegex(compose, r"(?m)^volumes:\n  postgres_data:\n?\Z")
        self.assertIn("- postgres_data:/var/lib/postgresql/data", compose)


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        EXPECTED.write_text(json.dumps(indexed_rows(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"written to {EXPECTED}")
    else:
        unittest.main()
