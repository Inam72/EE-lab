"""Stage DAG topological ordering and downstream stale propagation."""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence


class CycleError(ValueError):
    """Raised when the stage dependency graph contains a cycle."""


def topological_order(graph: Mapping[str, Sequence[str]]) -> list[str]:
    """Return a deterministic topological order for stage -> dependencies mapping."""
    indegree: dict[str, int] = {node: 0 for node in graph}
    dependents: dict[str, list[str]] = {node: [] for node in graph}

    for node, deps in graph.items():
        for dep in deps:
            if dep not in graph:
                raise KeyError(f"Stage {node!r} depends on unknown stage {dep!r}")
            indegree[node] += 1
            dependents[dep].append(node)

    ready = deque(sorted(node for node, deg in indegree.items() if deg == 0))
    order: list[str] = []

    while ready:
        current = ready.popleft()
        order.append(current)
        for child in sorted(dependents[current]):
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)

    if len(order) != len(graph):
        raise CycleError("Stage dependency graph contains a cycle")
    return order


def downstream_stages(graph: Mapping[str, Sequence[str]], changed_stage: str) -> set[str]:
    """Return all transitive downstream stages that depend on changed_stage."""
    dependents: dict[str, list[str]] = {node: [] for node in graph}
    for node, deps in graph.items():
        for dep in deps:
            if dep in dependents:
                dependents[dep].append(node)

    visited: set[str] = set()
    queue = deque(dependents.get(changed_stage, []))
    while queue:
        current = queue.popleft()
        if current in visited:
            continue
        visited.add(current)
        for nxt in dependents.get(current, []):
            if nxt not in visited:
                queue.append(nxt)
    return visited
