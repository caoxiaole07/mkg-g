"""`mkg` command line interface (stdlib only, no install required).

Entry point: ``python3 -m interfaces.cli <command> ...`` or the console script
``mkg`` after ``pip install -e .``.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional

from compiler.pipeline import compile_vault
from handoff.store import HandoffStore
from interfaces.http_server import run as run_http_server
from memory.model import MemoryRecord
from memory.store import MemoryStore
from retrieval.answer import answer as build_answer
from retrieval.evaluate import evaluate, load_questions
from retrieval.search import HybridRetriever
from vault.okf import Vault

STARTER_DOC = """---
id: getting-started
type: concept
title: 从这里开始
summary: 这是 mkg init 生成的示例知识条目，可替换成你自己的笔记。
tags: [okf, 起步]
updated: 2026-12-03
---

# 从这里开始

把 Markdown 笔记放进这个目录，在 frontmatter 里写清 `id`、`type`、`title`，
然后运行 `mkg vault index` 重新生成入口，再运行 `mkg compile` 建立检索索引。

## 写作约定

- `type` 只能是 concept、howto、reference、decision、metric 之一。
- 一篇文章只讲一个主题，标题层级保持三级以内。
- 需要被检索到的结论单独成段，避免埋在大段叙述里。
"""


SAMPLE_VAULT = Path(__file__).resolve().parents[1] / "examples" / "vault"


def _copy_sample_docs(vault: Path) -> int:
    """Copy the bundled example documents into ``vault`` without overwriting."""
    if not SAMPLE_VAULT.is_dir():
        raise FileNotFoundError(f"sample vault not found: {SAMPLE_VAULT}")
    copied = 0
    for source in sorted(SAMPLE_VAULT.rglob("*.md")):
        relative = source.relative_to(SAMPLE_VAULT)
        if relative.name == "index.md":  # regenerated from frontmatter below
            continue
        if any(part[:1] in (".", "_") for part in relative.parts):
            continue  # skip generated wiki pages and hidden dirs, not sample content
        target = vault / relative
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        copied += 1
    return copied


class CliUsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # argparse raises SystemExit otherwise; tests need a code
        raise CliUsageError(message)


def _add_json(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")


def _add_db(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--db", default=os.environ.get("MKG_DB", ".mkg/mkg.db"))


def _add_vault(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--vault", default=os.environ.get("MKG_VAULT", "vault"))


def _add_root(parser: argparse.ArgumentParser, name: str, env: str, default: str) -> None:
    parser.add_argument("--root", default=os.environ.get(env, default))


def _add_agent(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--agent", default=os.environ.get("MKG_AGENT", "local-agent"))


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="mkg", description="OKF knowledge base with multi-agent memory and handoff")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)

    init = sub.add_parser("init", help="create a new OKF vault skeleton")
    _add_vault(init)
    _add_db(init)
    _add_json(init)
    init.add_argument("--force", action="store_true")
    init.add_argument(
        "--with-samples",
        action="store_true",
        help="copy the bundled example vault documents into the new vault",
    )
    init.set_defaults(func=cmd_init)

    vault = sub.add_parser("vault", help="validate or re-index the vault")
    vault_sub = vault.add_subparsers(dest="vault_command", required=True, parser_class=_Parser)
    check = vault_sub.add_parser("check")
    _add_vault(check)
    _add_json(check)
    check.set_defaults(func=cmd_vault_check)
    index = vault_sub.add_parser("index")
    _add_vault(index)
    _add_json(index)
    index.set_defaults(func=cmd_vault_index)

    compile_cmd = sub.add_parser("compile", help="compile the vault into the local index")
    _add_vault(compile_cmd)
    _add_db(compile_cmd)
    _add_json(compile_cmd)
    compile_cmd.add_argument("--max-chars", type=int, default=600)
    compile_cmd.add_argument("--wiki-dir", default="", help="where to write the compiled wiki (default <vault>/_wiki)")
    compile_cmd.add_argument("--no-wiki", action="store_true", help="skip the interlinked wiki")
    compile_cmd.set_defaults(func=cmd_compile)

    search = sub.add_parser("search", help="hybrid search with citations")
    search.add_argument("query")
    _add_db(search)
    _add_json(search)
    search.add_argument("-k", type=int, default=5)
    search.add_argument("--graph", action="store_true", help="enable the optional graph channel")
    search.set_defaults(func=cmd_search)

    ask = sub.add_parser("ask", help="answer with forced citations or refuse")
    ask.add_argument("query")
    _add_db(ask)
    _add_json(ask)
    ask.add_argument("-k", type=int, default=5)
    ask.set_defaults(func=cmd_ask)

    show = sub.add_parser("show", help="open the source lines behind a citation")
    show.add_argument("citation")
    _add_db(show)
    _add_vault(show)
    _add_json(show)
    show.set_defaults(func=cmd_show)

    serve = sub.add_parser("serve", help="run the HTTP API (health/search/ask) for evaluation")
    _add_db(serve)
    serve.add_argument("--host", default=os.environ.get("MKG_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("MKG_PORT", "8000")))
    serve.set_defaults(func=cmd_serve)

    memory = sub.add_parser("memory", help="shared memory records")
    memory_sub = memory.add_subparsers(dest="memory_command", required=True, parser_class=_Parser)
    for name, handler in (("write", cmd_memory_write), ("list", cmd_memory_list), ("search", cmd_memory_search)):
        cmd = memory_sub.add_parser(name)
        _add_db(cmd)
        _add_root(cmd, "root", "MKG_MEMORY_ROOT", "memories")
        _add_agent(cmd)
        _add_json(cmd)
        if name == "write":
            cmd.add_argument("--kind", required=True, choices=("memory", "knowledge", "skill"))
            cmd.add_argument("--title", required=True)
            cmd.add_argument("--content", required=True)
            cmd.add_argument("--scope", default="private", choices=("private", "readonly", "shared"))
            cmd.add_argument("--confidence", type=float, default=0.5)
            cmd.add_argument("--tags", default="")
            cmd.add_argument("--refs", default="")
        if name == "list":
            cmd.add_argument("--kind", default=None)
            cmd.add_argument("--scope", default=None)
        if name == "search":
            cmd.add_argument("query")
        cmd.set_defaults(func=handler)

    handoff = sub.add_parser("handoff", help="agent handoff records")
    handoff_sub = handoff.add_subparsers(dest="handoff_command", required=True, parser_class=_Parser)
    create = handoff_sub.add_parser("create")
    _add_db(create)
    _add_root(create, "root", "MKG_HANDOFF_ROOT", "handoffs")
    _add_json(create)
    create.add_argument("--from", dest="from_agent", required=True)
    create.add_argument("--to", dest="to_agent", required=True)
    create.add_argument("--task", required=True)
    create.add_argument("--summary", required=True)
    create.add_argument("--memory-ids", default="")
    create.add_argument("--knowledge-refs", default="")
    create.add_argument("--vault-fingerprint", default="")
    create.set_defaults(func=cmd_handoff_create)
    for name, handler in (("list", cmd_handoff_list), ("show", cmd_handoff_show), ("accept", cmd_handoff_accept)):
        cmd = handoff_sub.add_parser(name)
        _add_db(cmd)
        _add_root(cmd, "root", "MKG_HANDOFF_ROOT", "handoffs")
        _add_json(cmd)
        if name == "list":
            cmd.add_argument("--to", dest="to_agent", default=None)
            cmd.add_argument("--status", default=None)
        else:
            cmd.add_argument("--id", required=True)
        if name == "accept":
            _add_agent(cmd)
        cmd.set_defaults(func=handler)

    evaluate_cmd = sub.add_parser("eval", help="run the fixed question set and report metrics")
    _add_db(evaluate_cmd)
    _add_json(evaluate_cmd)
    evaluate_cmd.add_argument("--questions", default="benchmarks/questions.jsonl")
    evaluate_cmd.add_argument("-k", type=int, default=5)
    evaluate_cmd.add_argument("--write-baseline", default="")
    evaluate_cmd.set_defaults(func=cmd_eval)
    return parser


# --------------------------------------------------------------------- commands
def _emit(payload: Dict[str, object], as_json: bool, human: List[str]) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for line in human:
            print(line)


def cmd_init(args) -> int:
    vault = Path(args.vault)
    if vault.exists() and any(vault.iterdir()) and not args.force:
        print(f"vault already exists and is not empty: {vault}", file=sys.stderr)
        return 2
    for directory in ("concepts", "howto", "references", "decisions", "metrics"):
        (vault / directory).mkdir(parents=True, exist_ok=True)
    starter = vault / "concepts" / "getting-started.md"
    if not starter.exists():
        starter.write_text(STARTER_DOC, encoding="utf-8")
    samples = _copy_sample_docs(vault) if args.with_samples else 0
    index_path = Vault(vault).write_index()
    payload = {"vault": str(vault), "index": index_path, "starter": str(starter), "samples": samples}
    human = [f"vault: {vault}", f"index: {index_path}"]
    if args.with_samples:
        human.append(f"samples: {samples} documents copied from {SAMPLE_VAULT}")
    human.append("next: mkg compile")
    _emit(payload, args.json, human)
    return 0


def cmd_vault_check(args) -> int:
    report = Vault(args.vault).check()
    payload = report.as_dict()
    human = [f"ok: {report.ok}", f"documents: {report.documents}"]
    human += [f"error: {item}" for item in report.errors]
    human += [f"warning: {item}" for item in report.warnings]
    _emit(payload, args.json, human)
    return 0 if report.ok else 2


def cmd_vault_index(args) -> int:
    path = Vault(args.vault).write_index()
    _emit({"index_path": path}, args.json, [path])
    return 0


def cmd_compile(args) -> int:
    result = compile_vault(
        args.vault,
        args.db,
        max_chars=args.max_chars,
        wiki_root=args.wiki_dir,
        emit_wiki=not args.no_wiki,
    )
    payload = result.as_dict()
    human = [
        f"documents: {result.documents}",
        f"chunks: {result.chunks}",
        f"fingerprint: {result.fingerprint}",
    ]
    if result.wiki:
        human.append(f"wiki: {result.wiki.root} ({result.wiki.pages} pages)")
    human += [f"error: {item}" for item in result.errors]
    _emit(payload, args.json, human)
    return 0 if result.ok else 2


def cmd_search(args) -> int:
    retriever = HybridRetriever(args.db)
    retriever.documents()  # trigger load before reading the fingerprint
    if not retriever.fingerprint:
        print(f"index is empty at {args.db}; run: mkg compile --vault <vault> --db {args.db}", file=sys.stderr)
    hits = retriever.search(args.query, k=args.k, graph=args.graph)
    payload = {
        "query": args.query,
        "index_fingerprint": retriever.fingerprint,
        "hits": [hit.as_dict() for hit in hits],
    }
    human = [
        f"{index}. {hit.citation} [{hit.doc_type}] {hit.heading} (final={hit.scores['final']:.3f})"
        for index, hit in enumerate(hits, start=1)
    ]
    if not hits:
        human = ["no hits"]
    _emit(payload, args.json, human)
    return 0


def cmd_ask(args) -> int:
    retriever = HybridRetriever(args.db)
    retriever.documents()  # trigger load before reading the fingerprint
    if not retriever.fingerprint:
        print(f"index is empty at {args.db}; run: mkg compile --vault <vault> --db {args.db}", file=sys.stderr)
    result = build_answer(args.query, retriever, k=args.k)
    payload = {"answer": result.as_dict(), "index_fingerprint": retriever.fingerprint}
    human = [result.text]
    if result.citations:
        human.append("sources: " + ", ".join(result.citations))
    _emit(payload, args.json, human)
    return 0


def cmd_show(args) -> int:
    retriever = HybridRetriever(args.db)
    hit = retriever.get_by_citation(args.citation)
    if hit is None:
        print(f"citation not found: {args.citation}", file=sys.stderr)
        return 2
    source = Path(args.vault) / hit.doc_path
    if source.exists():
        all_lines = source.read_text(encoding="utf-8").splitlines()
        excerpt = all_lines[hit.start_line - 1 : hit.end_line]
    else:
        excerpt = hit.text.splitlines()
    payload = {
        "citation": hit.citation,
        "doc_path": hit.doc_path,
        "title": hit.title,
        "heading": hit.heading,
        "start_line": hit.start_line,
        "end_line": hit.end_line,
        "lines": excerpt,
        "text": "\n".join(excerpt),
    }
    human = [f"{hit.doc_path}:{hit.start_line}-{hit.end_line} ({hit.heading})"]
    human += [f"{hit.start_line + offset}: {line}" for offset, line in enumerate(excerpt)]
    _emit(payload, args.json, human)
    return 0


def cmd_serve(args) -> int:
    return run_http_server(args.db, args.host, args.port)


def _split_arg(value: str) -> List[str]:
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def cmd_memory_write(args) -> int:
    record = MemoryRecord(
        kind=args.kind,
        title=args.title,
        content=args.content,
        source_agent=args.agent,
        scope=args.scope,
        confidence=args.confidence,
        tags=_split_arg(args.tags),
        refs=_split_arg(args.refs),
    )
    stored = MemoryStore(args.db, root=args.root).write(record, actor=args.agent)
    payload = stored.to_dict()
    _emit(payload, args.json, [f"wrote {stored.id} ({stored.kind}/{stored.scope}) by {stored.source_agent}"])
    return 0


def cmd_memory_list(args) -> int:
    records = MemoryStore(args.db, root=args.root).list(args.agent, kind=args.kind, scope=args.scope)
    payload = {"viewer": args.agent, "memories": [record.to_dict() for record in records]}
    human = [f"{record.kind}/{record.scope} {record.id} {record.title} (confidence={record.confidence})" for record in records]
    _emit(payload, args.json, human or ["no memories"])
    return 0


def cmd_memory_search(args) -> int:
    records = MemoryStore(args.db, root=args.root).search(args.query, viewer=args.agent)
    payload = {"viewer": args.agent, "memories": [record.to_dict() for record in records]}
    human = [f"{record.kind} {record.id} {record.title}" for record in records] or ["no memories"]
    _emit(payload, args.json, human)
    return 0


def cmd_handoff_create(args) -> int:
    record = HandoffStore(args.db, root=args.root).create(
        from_agent=args.from_agent,
        to_agent=args.to_agent,
        task=args.task,
        summary=args.summary,
        memory_ids=_split_arg(args.memory_ids),
        knowledge_refs=_split_arg(args.knowledge_refs),
        vault_fingerprint=args.vault_fingerprint,
    )
    payload = record.as_dict()
    _emit(payload, args.json, [f"created {record.id}: {record.from_agent} -> {record.to_agent}"])
    return 0


def cmd_handoff_list(args) -> int:
    records = HandoffStore(args.db, root=args.root).list(to_agent=args.to_agent, status=args.status)
    payload = {"handoffs": [record.as_dict() for record in records]}
    human = [f"{record.id} {record.from_agent}->{record.to_agent} [{record.status}] {record.task}" for record in records]
    _emit(payload, args.json, human or ["no handoffs"])
    return 0


def cmd_handoff_show(args) -> int:
    record = HandoffStore(args.db, root=args.root).get(args.id)
    payload = record.as_dict()
    _emit(payload, args.json, [json.dumps(payload, ensure_ascii=False, indent=2)])
    return 0


def cmd_handoff_accept(args) -> int:
    record = HandoffStore(args.db, root=args.root).accept(args.id, agent=args.agent)
    payload = record.as_dict()
    _emit(payload, args.json, [f"accepted {record.id} by {args.agent}"])
    return 0


def cmd_eval(args) -> int:
    retriever = HybridRetriever(args.db)
    report = evaluate(retriever, load_questions(args.questions), k=args.k)
    if args.write_baseline:
        target = Path(args.write_baseline)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    metrics = report["metrics"]
    human = [
        f"recall@{report['k']}: {metrics['recall_at_k']:.3f}",
        f"mrr: {metrics['mrr']:.3f}",
        f"faithfulness: {metrics['faithfulness']:.3f}",
        f"answer_rate: {metrics['answer_rate']:.3f}",
        f"questions: {report['questions']}",
    ]
    _emit(report, args.json, human)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        args = build_parser().parse_args(argv)
    except CliUsageError as exc:
        print(f"usage error: {exc}", file=sys.stderr)
        return 2
    try:
        return int(args.func(args))
    except (ValueError, KeyError, PermissionError, FileNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
