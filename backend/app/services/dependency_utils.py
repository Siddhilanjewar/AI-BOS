"""Pure graph utilities shared by WBS generation (Phase 3, validating an
in-memory LLM-proposed candidate graph keyed by task_code strings) and the
dependency engine (Phase 4, validating live edits against the persisted
graph keyed by task id integers). No DB/ORM access here on purpose --
callers pass plain edges so the same algorithm works for either."""
from typing import TypeVar

T = TypeVar("T")


def detect_cycle(edges: list[tuple[T, T]]) -> list[T] | None:
    """Given directed edges (predecessor, successor), returns the node
    sequence forming a cycle if one exists, else None. O(V+E) DFS."""
    graph: dict[T, list[T]] = {}
    nodes: set[T] = set()
    for predecessor, successor in edges:
        graph.setdefault(predecessor, []).append(successor)
        nodes.add(predecessor)
        nodes.add(successor)

    WHITE, GRAY, BLACK = 0, 1, 2
    color = {node: WHITE for node in nodes}
    path: list[T] = []

    def visit(node: T) -> list[T] | None:
        color[node] = GRAY
        path.append(node)
        for neighbor in graph.get(node, []):
            neighbor_color = color.get(neighbor, WHITE)
            if neighbor_color == GRAY:
                cycle_start = path.index(neighbor)
                return path[cycle_start:] + [neighbor]
            if neighbor_color == WHITE:
                found = visit(neighbor)
                if found:
                    return found
        path.pop()
        color[node] = BLACK
        return None

    for node in nodes:
        if color[node] == WHITE:
            found = visit(node)
            if found:
                return found
    return None
