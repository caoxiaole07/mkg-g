"""Command-line interface for the mkg knowledge base."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .answer import build_answer
from .compiler import Compiler
from .config import Config, resolve_config
from .frontmatter import dump as dump_frontmatter
from .handoff import HandoffService
from .memory import MemoryService
from .retrieval import HybridRetriever
from .store import SQLiteStore
from .vault import Vault

INDEX_TEMPLATE = """---
type: reference
title: Knowledge Base Index
---

# Knowledge Base Index

这是知识库的唯一入口（OKF: one index, one truth）。所有知识文件都从这里链接。
"""


def _sample_doc(path: Path, title: str, doc_type: str, tags: list[str], body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return
    meta = {"type": doc_type, "title": title, "tags": tags, "summary": body.splitlines()[0]}
    path.write_text(dump_frontmatter(meta) + "\n# " + title + "\n\n" + body + "\n",
                    encoding="utf-8")


def cmd_init(args: argparse.Namespace) -> int:
    config = resolve_config(root=args.root, vault=args.vault, db=args.db)
    config.vault.mkdir(parents=True, exist_ok=True)
    index = config.vault / "index.md"
    if not index.exists():
        index.write_text(INDEX_TEMPLATE, encoding="utf-8")
    if args.with_samples:
        _sample_doc(config.vault / "concepts" / "rag.md", "RAG 与混合检索", "concept",
                    ["rag", "retrieval"],
                    "RAG 先检索原文片段再生成答案，必须带可回溯源。混合检索用 BM25 抓精确命中、"
                    "向量抓语义相近，再用 RRF 融合与重排。")
        _sample_doc(config.vault / "howto" / "install.md", "本地启动知识库", "howto",
                    ["install", "cli"],
                    "运行 `mkg init --with-samples`、`mkg compile`、`mkg ask \"问题\"` 即可本地启动。")
        _sample_doc(config.vault / "decisions" / "stack.md", "技术栈决策", "decision",
                    ["stack", "python"],
                    "本期采用轻量 Python 实现，仅依赖标准库，本地优先，SQLite 存储元数据与向量。")
        _sample_doc(config.vault / "reference" / "errors.md", "错误码参考", "reference",
                    ["errors", "ops"],
                    "错误码 ERR_CONN_REFUSED 表示连接被拒绝，请检查防火墙策略与安全组规则。")
        links = "\n".join([
            "- [RAG 与混合检索](concepts/rag.md)",
            "- [本地启动知识库](howto/install.md)",
            "- [技术栈决策](decisions/stack.md)",
            "- [错误码参考](reference/errors.md)",
        ])
        index.write_text(INDEX_TEMPLATE + "\n## 知识文件\n\n" + links + "\n", encoding="utf-8")
    config.state.mkdir(parents=True, exist_ok=True)
    print(json.dumps({"ok": True, "root": str(config.root), "vault": str(config.vault),
                      "db": str(config.db)}, ensure_ascii=False, indent=2))
    return 0


def _config(args: argparse.Namespace) -> Config:
    return resolve_config(root=getattr(args, "root", None),
                          vault=getattr(args, "vault", None),
                          db=getattr(args, "db", None))


def cmd_validate(args: argparse.Namespace) -> int:
    config = _config(args)
    result = Vault(config.vault).validate()
    print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
    return 0 if result.ok else 1


def cmd_compile(args: argparse.Namespace) -> int:
    config = _config(args)
    with SQLiteStore(config.db) as store:
        result = Compiler(config, store).compile(max_chars=args.max_chars,
                                                 overlap=args.overlap)
    print(json.dumps({"ok": True, "documents": result.documents, "chunks": result.chunks,
                      "concepts": result.concepts, "manifest": str(config.manifest)},
                     ensure_ascii=False, indent=2))
    return 0


def _require_index(config: Config) -> None:
    if not config.db.exists():
        print("尚未编译索引，请先运行 `mkg compile`", file=sys.stderr)
        raise SystemExit(1)


def cmd_search(args: argparse.Namespace) -> int:
    config = _config(args)
    _require_index(config)
    with SQLiteStore(config.db) as store:
        results = HybridRetriever(store).search(args.query, k=args.k)
    print(json.dumps([r.as_dict() for r in results], ensure_ascii=False, indent=2))
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    config = _config(args)
    _require_index(config)
    with SQLiteStore(config.db) as store:
        results = HybridRetriever(store).search(args.query, k=args.k)
    payload = build_answer(args.query, results)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload["answer"])
    return 0


def cmd_memory_add(args: argparse.Namespace) -> int:
    config = _config(args)
    _require_index(config)
    with SQLiteStore(config.db) as store:
        record = MemoryService(store).add(kind=args.kind, scope=args.scope,
                                          agent=args.agent, content=args.content,
                                          confidence=args.confidence, tags=args.tags)
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0


def cmd_memory_list(args: argparse.Namespace) -> int:
    config = _config(args)
    _require_index(config)
    with SQLiteStore(config.db) as store:
        records = MemoryService(store).list(kind=args.kind, scope=args.scope,
                                            agent=args.agent)
    print(json.dumps(records, ensure_ascii=False, indent=2))
    return 0


def cmd_handoff_create(args: argparse.Namespace) -> int:
    config = _config(args)
    _require_index(config)
    with SQLiteStore(config.db) as store:
        record = HandoffService(store).create(
            from_agent=args.from_agent, to_agent=args.to_agent, task=args.task,
            summary=args.summary, memory_ids=args.memory, knowledge=args.knowledge)
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0


def cmd_handoff_list(args: argparse.Namespace) -> int:
    config = _config(args)
    _require_index(config)
    with SQLiteStore(config.db) as store:
        records = HandoffService(store).list(to_agent=args.to_agent, status=args.status)
    print(json.dumps(records, ensure_ascii=False, indent=2))
    return 0


def cmd_handoff_resume(args: argparse.Namespace) -> int:
    config = _config(args)
    _require_index(config)
    with SQLiteStore(config.db) as store:
        record = HandoffService(store).resume(args.agent, handoff_id=args.id,
                                              acknowledge=not args.no_ack)
    if record is None:
        print(json.dumps({"ok": False, "message": "no open handoff for this agent"},
                         ensure_ascii=False))
        return 1
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .mcp_server import run_stdio
    config = _config(args)
    run_stdio(config)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mkg", description="OKF personal knowledge base")
    parser.add_argument("--version", action="version", version=f"mkg {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", help="knowledge base root (default: MKG_HOME or cwd)")
    common.add_argument("--vault", help="vault directory (default: <root>/vault)")
    common.add_argument("--db", help="sqlite path (default: <root>/.mkg/index.db)")

    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", parents=[common], help="initialise OKF vault")
    p_init.add_argument("--with-samples", action="store_true", help="add sample documents")
    p_init.set_defaults(func=cmd_init)

    p_validate = sub.add_parser("validate", parents=[common], help="validate OKF vault")
    p_validate.set_defaults(func=cmd_validate)

    p_compile = sub.add_parser("compile", parents=[common], help="compile vault into index")
    p_compile.add_argument("--max-chars", type=int, default=600)
    p_compile.add_argument("--overlap", type=int, default=80)
    p_compile.set_defaults(func=cmd_compile)

    p_search = sub.add_parser("search", parents=[common], help="hybrid search")
    p_search.add_argument("query")
    p_search.add_argument("-k", type=int, default=5)
    p_search.set_defaults(func=cmd_search)

    p_ask = sub.add_parser("ask", parents=[common], help="answer with citations")
    p_ask.add_argument("query")
    p_ask.add_argument("-k", type=int, default=5)
    p_ask.add_argument("--json", action="store_true")
    p_ask.set_defaults(func=cmd_ask)

    p_memory = sub.add_parser("memory", parents=[common], help="shared memory operations")
    memory_sub = p_memory.add_subparsers(dest="memory_command", required=True)
    m_add = memory_sub.add_parser("add", parents=[common], help="add a memory record")
    m_add.add_argument("--kind", choices=["memory", "knowledge", "skill"], default="memory")
    m_add.add_argument("--scope", choices=["personal", "team", "project", "agent"],
                       default="team")
    m_add.add_argument("--agent", required=True)
    m_add.add_argument("--content", required=True)
    m_add.add_argument("--confidence", type=float, default=0.8)
    m_add.add_argument("--tags", nargs="*", default=[])
    m_add.set_defaults(func=cmd_memory_add)
    m_list = memory_sub.add_parser("list", parents=[common], help="list memories")
    m_list.add_argument("--kind", choices=["memory", "knowledge", "skill"])
    m_list.add_argument("--scope", choices=["personal", "team", "project", "agent"])
    m_list.add_argument("--agent")
    m_list.set_defaults(func=cmd_memory_list)

    p_handoff = sub.add_parser("handoff", parents=[common], help="agent handoff operations")
    handoff_sub = p_handoff.add_subparsers(dest="handoff_command", required=True)
    h_create = handoff_sub.add_parser("create", parents=[common], help="create handoff")
    h_create.add_argument("--from-agent", required=True)
    h_create.add_argument("--to-agent", required=True)
    h_create.add_argument("--task", required=True)
    h_create.add_argument("--summary", default="")
    h_create.add_argument("--memory", nargs="*", default=[])
    h_create.add_argument("--knowledge", nargs="*", default=[])
    h_create.set_defaults(func=cmd_handoff_create)
    h_list = handoff_sub.add_parser("list", parents=[common], help="list handoffs")
    h_list.add_argument("--to-agent")
    h_list.add_argument("--status")
    h_list.set_defaults(func=cmd_handoff_list)
    h_resume = handoff_sub.add_parser("resume", parents=[common], help="resume a handoff")
    h_resume.add_argument("--agent", required=True)
    h_resume.add_argument("--id")
    h_resume.add_argument("--no-ack", action="store_true")
    h_resume.set_defaults(func=cmd_handoff_resume)

    p_serve = sub.add_parser("serve", parents=[common], help="run MCP stdio server")
    p_serve.set_defaults(func=cmd_serve)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, SystemExit) as exc:
        if isinstance(exc, SystemExit):
            raise
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())