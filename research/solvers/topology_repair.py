"""Bounded search guided by hard difference-constraint path contradictions."""
from collections import deque
import heapq
import time

import numpy as np


def minimum_sizes(inst, boxes, trust):
    sizes = boxes[:, 2:].copy()
    sizes[inst.is_soft] /= trust
    return sizes


def find_path_conflict(inst, boxes, rel, trust=2.):
    """Return a positive cycle or a minimum-size path exceeding an exact anchor.

    Absence of a conflict is necessary, not sufficient, for the area-constrained
    convex problem. All edges are retained until an explicit contradiction exists.
    """
    n = inst.block_count
    sizes, pinned = minimum_sizes(inst, boxes, trust), inst.is_preplaced
    for axis in (0, 1):
        outgoing, indegree = [[] for _ in range(n)], [0] * n
        for d, lo, hi in rel.values():
            if d == axis:
                lo, hi = int(lo), int(hi)
                outgoing[lo].append(hi)
                indegree[hi] += 1
        queue = deque(i for i in range(n) if indegree[i] == 0)
        order = []
        while queue:
            u = queue.popleft()
            order.append(u)
            for v in outgoing[u]:
                indegree[v] -= 1
                if indegree[v] == 0:
                    queue.append(v)
        if len(order) != n:
            color, stack = [0] * n, []

            def visit(u):
                color[u] = 1
                stack.append(u)
                for v in outgoing[u]:
                    if color[v] == 1:
                        return stack[stack.index(v):] + [v]
                    if color[v] == 0:
                        cycle = visit(v)
                        if cycle:
                            return cycle
                stack.pop()
                color[u] = 2
                return None

            for u in range(n):
                if color[u] == 0:
                    cycle = visit(u)
                    if cycle:
                        return {"kind": "positive_cycle", "axis": axis, "nodes": cycle}
        earliest, predecessor = np.zeros(n), [None] * n
        earliest[pinned] = boxes[pinned, axis]
        for u in order:
            for v in outgoing[u]:
                required = earliest[u] + sizes[u, axis]
                if required > earliest[v] + 1e-8:
                    predecessor[v] = u
                    if pinned[v] and required > boxes[v, axis] + 1e-8:
                        nodes, node = [], v
                        while node is not None:
                            nodes.append(node)
                            node = predecessor[node]
                        return {"kind": "path_exceeds_anchor", "axis": axis, "nodes": nodes[::-1],
                                "minimum_position": float(required), "anchor_position": float(boxes[v, axis])}
                    earliest[v] = required
    return None


def repair_relations(inst, boxes, rel, trust=2., max_states=32, max_depth=4, seconds=.3):
    started = time.perf_counter()
    initial = find_path_conflict(inst, boxes, rel, trust)
    if initial is None:
        return rel, {"status": "unchanged", "expanded": 0, "seconds": time.perf_counter() - started}
    sizes, pinned = minimum_sizes(inst, boxes, trust), inst.is_preplaced
    frontier, visited = [(0., 0, rel, {}, 0)], {()}
    counter, expanded = 0, 0
    while frontier and expanded < max_states and time.perf_counter() - started < seconds:
        cost, _, active, edits, depth = heapq.heappop(frontier)
        conflict = find_path_conflict(inst, boxes, active, trust)
        expanded += 1
        if conflict is None:
            changes = [{"pair": list(key), "relation": list(value)} for key, value in sorted(edits.items())]
            return active, {"status": "repaired", "expanded": expanded, "initial_conflict": initial,
                            "changes": changes, "seconds": time.perf_counter() - started}
        if depth >= max_depth:
            continue
        other = 1 - conflict["axis"]
        nodes = conflict["nodes"]
        for u, v in zip(nodes, nodes[1:]):
            if pinned[u] and pinned[v]:
                continue
            key = (min(u, v), max(u, v))
            for lo, hi in ((u, v), (v, u)):
                if pinned[hi] and boxes[hi, other] < sizes[lo, other] - 1e-8:
                    continue
                relation = (other, lo, hi)
                updated = dict(edits)
                if relation == rel[key]:
                    updated.pop(key, None)
                else:
                    updated[key] = relation
                signature = tuple((key[0], key[1], *value) for key, value in sorted(updated.items()))
                if signature in visited:
                    continue
                visited.add(signature)
                candidate = dict(active)
                candidate[key] = relation
                movement = max(0., boxes[lo, other] + sizes[lo, other] - boxes[hi, other]) / inst.s
                counter += 1
                heapq.heappush(frontier, (cost + movement + .001, counter, candidate, updated, depth + 1))
        if len(frontier) > max_states * 2:
            frontier = heapq.nsmallest(max_states, frontier)
    return rel, {"status": "no_repair", "expanded": expanded, "initial_conflict": initial,
                 "seconds": time.perf_counter() - started}
