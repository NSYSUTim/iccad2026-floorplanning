"""Transitive reduction of same-axis non-overlap constraints with positive sizes."""
from collections import deque


def reduce_relations(rel, n):
    """Keep equivalent reachability on each axis; leave cyclic axes untouched.

    A path u -> k -> v implies x[u]+w[u] <= x[v], since w[k] > 0.
    Thus its direct u -> v edge is redundant even when widths are variables.
    """
    result = {}
    for axis in (0, 1):
        # NumPy int64 shifts would overflow above node 63. Python integers keep
        # the reachability bitsets arbitrary-precision for all contest sizes.
        edges = [(key, int(lo), int(hi)) for key, (d, lo, hi) in rel.items() if d == axis]
        outgoing = [[] for _ in range(n)]
        indegree = [0] * n
        for key, lo, hi in edges:
            outgoing[lo].append((hi, key))
            indegree[hi] += 1
        queue = deque(i for i in range(n) if indegree[i] == 0)
        order = []
        while queue:
            u = queue.popleft()
            order.append(u)
            for v, _ in outgoing[u]:
                indegree[v] -= 1
                if indegree[v] == 0:
                    queue.append(v)
        if len(order) != n:
            result.update({key: (axis, lo, hi) for key, lo, hi in edges})
            continue
        rank = {node: i for i, node in enumerate(order)}
        reachable = [0] * n
        for u in reversed(order):
            covered = 0
            for v, key in sorted(outgoing[u], key=lambda item: rank[item[0]]):
                if not (covered >> v) & 1:
                    result[key] = (axis, u, v)
                covered |= (1 << v) | reachable[v]
            reachable[u] = covered
    return result
