"""Command line entrypoint for the PostgreSQL RAG reference harness."""

from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import asdict

from .store import PostgresStore


def main() -> None:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--database-url",
        help="PostgreSQL connection for this command; replaces DATABASE_URL. One database holds many projects: "
        "use another one only to keep an organization's code apart",
    )
    parser = argparse.ArgumentParser(prog="adk-rag-postgres-harness")
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name, **kwargs):
        return sub.add_parser(name, parents=[common], **kwargs)

    command("migrate")

    index_parser = command("index", help="sync a repository, embedding only what changed")
    index_parser.add_argument("root")
    index_parser.add_argument("--project", help="defaults to the folder name")
    index_parser.add_argument("--move", action="store_true", help="the project now lives in this folder")

    search_parser = command("search", help="search by meaning and text; text comes from disk")
    search_parser.add_argument("query")
    search_parser.add_argument("--project", required=True)
    search_parser.add_argument("--collection", choices=("code", "docs"))
    search_parser.add_argument("--top-k", type=int, default=8)
    search_parser.add_argument("--json", action="store_true")

    symbol_parser = command("symbol", help="where a function, component or type is defined")
    symbol_parser.add_argument("name")
    symbol_parser.add_argument("--project", required=True)

    uses_parser = command("uses", help="which files import a name or a file path")
    uses_parser.add_argument("name")
    uses_parser.add_argument("--project", required=True)

    read_parser = command("read", help="read lines of an indexed file")
    read_parser.add_argument("path")
    read_parser.add_argument("--project", required=True)
    read_parser.add_argument("--start", type=int, default=1)
    read_parser.add_argument("--end", type=int)

    verify_parser = command(
        "verify-index", help="check, without writing or embedding, that this code rebuilds the indexed chunks"
    )
    verify_parser.add_argument("--project", required=True)
    verify_parser.add_argument("--json", action="store_true")

    queries_parser = command("queries", help="the questions recorded locally, newest first")
    queries_parser.add_argument("--project", required=True)
    queries_parser.add_argument("--limit", type=int, default=50)
    queries_parser.add_argument("--json", action="store_true")

    mcp_parser = command("mcp", help="serve the same tools to an agent over MCP (stdio)")
    mcp_parser.add_argument("--project", required=True)

    remember_parser = command("remember", help="save a decision to the repository file and the database")
    remember_parser.add_argument("text")
    remember_parser.add_argument("--project", required=True)
    remember_parser.add_argument("--source", required=True, help="where it came from: a file, a PR, a conversation")
    remember_parser.add_argument("--kind", default="note", choices=("decision", "convention", "handoff", "note"))
    remember_parser.add_argument("--supersedes", help="the id of the memory this one replaces")

    recall_parser = command("recall", help="search memories and feature progress and handoff logs")
    recall_parser.add_argument("query")
    recall_parser.add_argument("--project", required=True)
    recall_parser.add_argument("--kind", choices=("decision", "convention", "handoff", "note", "progress"))
    recall_parser.add_argument("--top-k", type=int, default=8)
    recall_parser.add_argument("--include-superseded", action="store_true")
    recall_parser.add_argument("--json", action="store_true")

    args = parser.parse_args()
    if args.database_url:
        os.environ["DATABASE_URL"] = args.database_url
    from .query_log import log_query

    if args.command == "migrate":
        PostgresStore().migrate()
        print("migrations applied")
    elif args.command == "index":
        from .ingest import sync

        try:
            report = sync(args.root, args.project, verbose=True, move=args.move)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        for path, reason in report.skipped:
            print(f"skipped {path}: {reason}")
        print(
            f"{report.project}: {report.files} files, {report.changed} changed, {report.removed} removed, "
            f"{report.embedded} chunks embedded with {report.model}, {report.memories} memories restored"
        )
    elif args.command == "verify-index":
        from .verify import verify_index

        try:
            report = verify_index(args.project)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        if args.json:
            print(json.dumps({**asdict(report), "ok": report.ok}, ensure_ascii=False, indent=2))
        else:
            for path, reason in report.skipped:
                print(f"skipped {path}: {reason}")
            for path, difference in report.differences:
                print(f"DIFFERS {path}: {difference}")
            print(
                f"{report.project}: {report.checked} of {report.files} files checked, {report.chunks} chunks and "
                f"{report.memories} memories match, {len(report.skipped)} skipped, {len(report.differences)} differ"
            )
            for model, (covered, total) in report.vectors.items():
                print(f"  {model}: {covered} of {total} content hashes have a vector")
        if not report.ok:
            raise SystemExit(1)
    elif args.command == "read":
        from .retrieval import read_file

        try:
            result = read_file(args.path, args.project, args.start, args.end)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        print(result.text)
    elif args.command == "queries":
        rows = PostgresStore().recent_queries(args.project, args.limit)
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2, default=str))
            return
        for row in rows:
            print(f"{row['created_at']:%Y-%m-%d %H:%M}  {row['entry']}  {row['tool']}  {row['query'][:80]}")
    elif args.command == "mcp":
        from .mcp_server import ProjectNotIndexed, build_server, check_project

        store = PostgresStore()
        try:
            check_project(args.project, store)
        except ProjectNotIndexed as exc:
            raise SystemExit(str(exc)) from exc
        build_server(args.project, store=store).run("stdio")
    elif args.command == "remember":
        from .memory import MemoryRefused, remember

        try:
            memory, embedded = remember(args.text, args.project, args.source, args.kind, args.supersedes)
        except MemoryRefused as exc:
            raise SystemExit(str(exc)) from exc
        print(f"saved {memory.id}" + ("" if embedded else " without a vector; the next index embeds it"))
    elif args.command == "recall":
        from .memory import recall

        started = time.perf_counter()
        hits = recall(args.query, args.project, args.kind, args.top_k, args.include_superseded)
        log_query(PostgresStore(), args.project, "cli", "recall", args.query, started, [hit.source for hit in hits], "memory")
        if args.json:
            print(json.dumps([asdict(hit) for hit in hits], ensure_ascii=False, indent=2))
            return
        for hit in hits:
            where = hit.memory_id if hit.origin == "memory" else f"{hit.source}:{hit.start_line}-{hit.end_line}"
            first_line = hit.text.splitlines()[0][:80] if hit.text else ""
            print(f"{hit.score:.4f}  {hit.kind}  {where}  {first_line}")
    elif args.command == "symbol":
        from .retrieval import find_symbol

        for row in find_symbol(args.name, args.project):
            exported = "exported " if row["exported"] else ""
            print(f"{row['path']}:{row['start_line']}-{row['end_line']}  {exported}{row['kind']} {row['name']}")
    elif args.command == "uses":
        from .retrieval import where_used

        for row in where_used(args.name, args.project):
            target = row["resolved_path"] or row["specifier"]
            print(f"{row['path']}  {row['name']} as {row['alias'] or '-'} from {target}")
    else:
        from .retrieval import search_code

        started = time.perf_counter()
        hits = search_code(args.query, args.project, args.collection, args.top_k)
        log_query(PostgresStore(), args.project, "cli", "search", args.query, started, [hit.path for hit in hits], args.collection)
        if args.json:
            print(json.dumps([asdict(hit) for hit in hits], ensure_ascii=False, indent=2))
            return
        for hit in hits:
            stale = " (changed since indexing)" if hit.stale else ""
            print(f"{hit.score:.4f}  {hit.path}:{hit.start_line}-{hit.end_line}  {hit.kind} {hit.name}{stale}")


if __name__ == "__main__":
    main()
