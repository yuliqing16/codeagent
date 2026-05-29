"""Parent-child relationship tracking for the subagent spawn tree."""

from __future__ import annotations


class SpawnTree:
    def __init__(self) -> None:
        self._edges: dict[str, set[str]] = {}
        self._parents: dict[str, str | None] = {}

    def add_edge(self, parent_id: str | None, child_id: str) -> None:
        self._parents[child_id] = parent_id
        if parent_id is not None:
            self._edges.setdefault(parent_id, set()).add(child_id)
        self._edges.setdefault(child_id, set())

    def remove_node(self, node_id: str) -> None:
        stack = [node_id]
        while stack:
            current = stack.pop()
            for child in list(self._edges.get(current, set())):
                stack.append(child)
            parent = self._parents.pop(current, None)
            if parent is not None and parent in self._edges:
                self._edges[parent].discard(current)
            self._edges.pop(current, None)

    def parent_of(self, node_id: str) -> str | None:
        return self._parents.get(node_id)

    def children_of(self, node_id: str) -> set[str]:
        return self._edges.get(node_id, set()).copy()

    def depth(self, node_id: str) -> int:
        d = 0
        current = node_id
        while True:
            parent = self._parents.get(current)
            if parent is None:
                return d
            d += 1
            current = parent

    def all_descendants(self, node_id: str) -> set[str]:
        result: set[str] = set()
        stack = list(self._edges.get(node_id, set()))
        while stack:
            child = stack.pop()
            if child in result:
                continue
            result.add(child)
            stack.extend(self._edges.get(child, set()))
        return result

    def to_dict(self) -> dict[str, str | None]:
        return dict(self._parents)

    @classmethod
    def from_dict(cls, data: dict[str, str | None]) -> SpawnTree:
        tree = cls()
        for child_id, parent_id in data.items():
            tree._parents[child_id] = parent_id
            tree._edges.setdefault(child_id, set())
            if parent_id is not None:
                tree._edges.setdefault(parent_id, set()).add(child_id)
        return tree