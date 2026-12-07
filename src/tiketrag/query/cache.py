"""ACL-scoped in-memory LRU cache to accelerate repeated queries without cross-group leakage."""

from collections import OrderedDict

from tiketrag.schemas import ACLContext, CitedAnswer


class ACLScopedQueryCache:
    """LRU cache keyed strictly by (tenant_id, sorted groups, normalized question)."""

    def __init__(self, max_size: int = 256) -> None:
        self._max_size = max_size
        self._store: OrderedDict[tuple[str, tuple[str, ...], str], CitedAnswer] = OrderedDict()

    @staticmethod
    def _make_key(acl: ACLContext, question: str) -> tuple[str, tuple[str, ...], str]:
        return (acl.tenant_id, tuple(sorted(set(acl.groups))), " ".join(question.lower().split()))

    def get(self, acl: ACLContext, question: str) -> CitedAnswer | None:
        key = self._make_key(acl, question)
        hit = self._store.get(key)
        if hit is not None:
            self._store.move_to_end(key)
        return hit

    def put(self, acl: ACLContext, question: str, answer: CitedAnswer) -> None:
        key = self._make_key(acl, question)
        self._store[key] = answer
        self._store.move_to_end(key)
        while len(self._store) > self._max_size:
            self._store.popitem(last=False)

    def invalidate_all(self) -> None:
        self._store.clear()
