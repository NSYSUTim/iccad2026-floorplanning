import numpy as np

from solvers.relation_reduction import reduce_relations


def reachability(rel, n, axis):
    paths = np.zeros((n, n), dtype=bool)
    for d, lo, hi in rel.values():
        if d == axis:
            paths[lo, hi] = True
    for k in range(n):
        paths |= paths[:, k, None] & paths[None, k, :]
    return paths


def test_reduction_preserves_all_implied_separations_on_both_axes():
    rng = np.random.default_rng(2026)
    n = 60
    orders = [rng.permutation(n), rng.permutation(n)]
    rank = [np.argsort(order) for order in orders]
    rel = {}
    for i in range(n):
        for j in range(i + 1, n):
            axis = int(rng.integers(0, 2))
            lo, hi = (i, j) if rank[axis][i] < rank[axis][j] else (j, i)
            rel[(i, j)] = (axis, lo, hi)
    reduced = reduce_relations(rel, n)
    assert len(reduced) < len(rel) / 3
    for axis in (0, 1):
        np.testing.assert_array_equal(reachability(rel, n, axis), reachability(reduced, n, axis))


def test_cycle_is_preserved_for_solver_to_detect_infeasibility():
    rel = {(0, 1): (0, 0, 1), (1, 2): (0, 1, 2), (0, 2): (0, 2, 0)}
    assert reduce_relations(rel, 3) == rel


def test_numpy_indices_above_64_preserve_separations():
    n = 120
    rel = {(i, j): (0, np.int64(i), np.int64(j)) for i in range(n) for j in range(i + 1, n)}
    reduced = reduce_relations(rel, n)
    assert len(reduced) == n - 1
    np.testing.assert_array_equal(reachability(rel, n, 0), reachability(reduced, n, 0))
