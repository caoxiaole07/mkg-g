#!/usr/bin/env bash
# One-command demo: compile the example vault, answer three question types,
# show a citation, exercise memory + handoff across two agents, run eval, then
# run the full test suite.
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

WORK="${TMPDIR:-/tmp}/mkg-quickstart"
rm -rf "$WORK"
mkdir -p "$WORK"

DB="$WORK/mkg.db"
echo "== 1/7 vault check =="
python3 -m interfaces.cli vault check --vault examples/vault

echo "== 2/7 compile =="
python3 -m interfaces.cli compile --vault examples/vault --db "$DB"

echo "== 3/7 exact question (BM25) =="
python3 -m interfaces.cli ask "RRF 的 k 常量默认取多少" --db "$DB"

echo "== 4/7 semantic question (vector) =="
python3 -m interfaces.cli ask "怎么避免大模型一本正经地胡说" --db "$DB"

echo "== 5/7 aggregate question (cross-document) =="
python3 -m interfaces.cli ask "多 Agent 共享知识库分几个阶段，每个阶段交付什么" --db "$DB"

echo "== 6/7 memory reuse + handoff =="
python3 -m interfaces.cli memory write --db "$DB" --root "$WORK/memories" \
  --agent codex --kind skill --title "检索无结果排查顺序" \
  --content "先查分块，再查 BM25 与向量通道，最后才怀疑模型。" --scope shared --confidence 0.9
python3 -m interfaces.cli memory search "排查顺序" --db "$DB" --root "$WORK/memories" --agent claude
HID="$(python3 -m interfaces.cli handoff create --db "$DB" --root "$WORK/handoffs" \
  --from codex --to claude --task "接续检索调优" --summary "经验已写入共享记忆" \
  --knowledge-refs "concepts/hybrid-retrieval.md#c1" --json \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')"
python3 -m interfaces.cli handoff accept --db "$DB" --root "$WORK/handoffs" --id "$HID" --agent claude

echo "== 7/7 eval (Recall/MRR/faithfulness) =="
python3 -m interfaces.cli eval --db "$DB" --questions benchmarks/questions.jsonl

echo "== tests =="
python3 -m unittest discover -s tests
