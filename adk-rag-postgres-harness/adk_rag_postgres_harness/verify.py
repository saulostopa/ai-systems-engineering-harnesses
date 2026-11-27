"""Check, without writing, that the current code rebuilds the chunks already indexed.

Vectors are cached by `(content_hash, model)`, so they stay valid only while the
code splits each file into the same chunks. For every file whose hash on disk still
matches the database, the chunks are built again with the code `index` uses and
compared with the stored rows. Nothing is written and no model is called.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from .code_chunks import CHUNKER_VERSION
from .ingest import _inspect, _read_file
from .store import PostgresStore, _require_psycopg, search_text

# Compared in this order; a difference names the first field that differs.
_CHUNK_FIELDS = ("kind", "name", "start_line", "end_line", "content_hash", "search_text")


@dataclass
class VerifyReport:
    project: str
    root: str
    files: int = 0
    checked: int = 0
    chunks: int = 0
    memories: int = 0
    skipped: list[tuple[str, str]] = field(default_factory=list)  # path and reason
    differences: list[tuple[str, str]] = field(default_factory=list)  # path or memory id, and what differs
    vectors: dict[str, tuple[int, int]] = field(default_factory=dict)  # model: (hashes with a vector, all hashes)

    @property
    def ok(self) -> bool:
        return not self.differences


def _read_only(store: PostgresStore):
    psycopg = _require_psycopg()
    conn = psycopg.connect(store.url, row_factory=psycopg.rows.dict_row, options="-c default_transaction_read_only=on")
    conn.read_only = True
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    return conn


def _shown(name: str, value) -> str:
    if name == "content_hash":
        return value[:12]
    if name == "search_text":
        return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
    return repr(value)


def _compare_chunks(indexed: list[dict], rebuilt: list[dict]) -> str | None:
    if len(indexed) != len(rebuilt):
        return f"{len(indexed)} chunks indexed, {len(rebuilt)} now"
    for number, (old, new) in enumerate(zip(indexed, rebuilt), 1):
        for name in _CHUNK_FIELDS:
            if old[name] != new[name]:
                return (
                    f"chunk {number} (lines {old['start_line']}-{old['end_line']}): "
                    f"{name} {_shown(name, old[name])} indexed, {_shown(name, new[name])} now"
                )
    return None


def verify_index(project: str, store: PostgresStore | None = None) -> VerifyReport:
    store = store or PostgresStore()
    with _read_only(store) as conn:
        found = conn.execute("SELECT id, root FROM projects WHERE name = %s", (project,)).fetchone()
        if found is None:
            names = [row["name"] for row in conn.execute("SELECT name FROM projects ORDER BY name")]
            raise ValueError(f"project {project!r} is not in this database; it holds: {', '.join(names) or 'none'}")
        project_id, root = found["id"], Path(found["root"])
        files = list(conn.execute(
            """
            SELECT id, path, content_hash, collection, language, chunker_version
            FROM files WHERE project_id = %s ORDER BY path
            """,
            (project_id,),
        ))
        chunks: dict[int, list[dict]] = {}
        for row in conn.execute(
            """
            SELECT file_id, kind, name, start_line, end_line, content_hash, search_text
            FROM chunks WHERE project_id = %s ORDER BY file_id, id
            """,
            (project_id,),
        ):
            chunks.setdefault(row["file_id"], []).append(row)
        memories = list(conn.execute(
            "SELECT id, text, source, content_hash, search_text FROM memories WHERE project_id = %s ORDER BY id",
            (project_id,),
        ))
        vectors = {
            row["model"]: (row["covered"], row["total"])
            for row in conn.execute(
                """
                WITH hashes AS (
                    SELECT content_hash FROM chunks WHERE project_id = %(id)s
                    UNION SELECT content_hash FROM memories WHERE project_id = %(id)s
                )
                SELECT m.model,
                       count(e.content_hash) AS covered,
                       (SELECT count(*) FROM hashes) AS total
                FROM (SELECT DISTINCT model FROM embeddings) AS m
                CROSS JOIN hashes h
                LEFT JOIN embeddings e ON e.content_hash = h.content_hash AND e.model = m.model
                GROUP BY m.model ORDER BY m.model
                """,
                {"id": project_id},
            )
        }

    report = VerifyReport(project, str(root), files=len(files), memories=len(memories), vectors=vectors)
    for file in files:
        path = file["path"]
        full = root / path
        if not full.is_file():
            report.skipped.append((path, "missing on disk"))
            continue
        digest, reason = _inspect(root, str(full))
        if reason:
            report.skipped.append((path, reason))
            continue
        if digest != file["content_hash"]:
            report.skipped.append((path, "changed on disk since indexing"))
            continue
        if file["chunker_version"] != CHUNKER_VERSION:
            report.skipped.append((path, f"indexed with chunker {file['chunker_version']}, the next index chunks it again"))
            continue
        rebuilt = _read_file(root, str(full), digest)
        report.checked += 1
        if (rebuilt.collection, rebuilt.language) != (file["collection"], file["language"]):
            report.differences.append((
                path, f"collection/language {file['collection']}/{file['language']} indexed, "
                f"{rebuilt.collection}/{rebuilt.language} now",
            ))
            continue
        indexed = chunks.get(file["id"], [])
        rows = [
            {
                "kind": chunk.kind, "name": chunk.name, "start_line": chunk.start_line, "end_line": chunk.end_line,
                "content_hash": chunk.content_hash, "search_text": search_text(path, chunk.content),
            }
            for chunk in rebuilt.chunks
        ]
        difference = _compare_chunks(indexed, rows)
        if difference:
            report.differences.append((path, difference))
        else:
            report.chunks += len(rows)
    for memory in memories:
        if memory["content_hash"] != hashlib.sha256(memory["text"].encode("utf-8")).hexdigest():
            report.differences.append((f"memory {memory['id']}", "content_hash differs from its text"))
        elif memory["search_text"] != search_text(memory["source"], memory["text"]):
            report.differences.append((f"memory {memory['id']}", "search_text differs"))
    return report
