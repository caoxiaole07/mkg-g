"""Optional graph-proximity channel built from OKF ``links`` frontmatter."""
from __future__ import annotations

import json
from typing import Dict, Iterable, List, Set


def build_graph(documents: Iterable[Dict[str, object]]) -> Dict[str, Set[str]]:
    docs = list(documents)
    id_to_path = {str(doc.get("doc_id") or ""): str(doc["path"]) for doc in docs}
    graph: Dict[str, Set[str]] = {str(doc["path"]): set() for doc in docs}
    for doc in docs:
        path = str(doc["path"])
        links = doc.get("links") or []
        if isinstance(links, str):
            try:
                links = json.loads(links)
            except ValueError:
                links = [links]
        for link in links:
            target = id_to_path.get(str(link))
            if target and target != path:
                graph[path].add(target)
                graph.setdefault(target, set()).add(path)
    return graph


def graph_neighbors(graph: Dict[str, Set[str]], seeds: Iterable[str], depth: int = 1) -> List[str]:
    frontier = {seed for seed in seeds if seed in graph}
    seen: Set[str] = set(frontier)
    for _ in range(max(depth, 0)):
        next_frontier: Set[str] = set()
        for node in frontier:
            next_frontier.update(graph.get(node, set()))
        frontier = next_frontier - seen
        seen.update(frontier)
    return sorted(seen)
