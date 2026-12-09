"""Small dense linear-algebra helpers for terminal-level RC reduction.

PEX88 stays dependency-free in the base install.  NumPy is used when the
host provides it; otherwise a pure-Python Gaussian elimination handles the
small nets that are safe for exact terminal reduction.
"""

import math

try:  # optional acceleration; tests run without NumPy
    import numpy as _np
except Exception:  # pragma: no cover - exercised on minimal hosts
    _np = None


class SingularMatrix(ValueError):
    pass


def zeros(n, m=None):
    if m is None:
        m = n
    return [[0.0] * m for _ in range(n)]


def identity(n):
    out = zeros(n)
    for i in range(n):
        out[i][i] = 1.0
    return out


def transpose(a):
    if not a:
        return []
    return [list(row) for row in zip(*a)]


def matmul(a, b):
    if not a or not b:
        return []
    n, k, m = len(a), len(b), len(b[0])
    out = zeros(n, m)
    for i in range(n):
        ai = a[i]
        oi = out[i]
        for p in range(k):
            value = ai[p]
            if value == 0.0:
                continue
            bp = b[p]
            for j in range(m):
                oi[j] += value * bp[j]
    return out


def matvec(a, x):
    return [sum(v * y for v, y in zip(row, x)) for row in a]


def _solve_numpy(a, b):
    aa = _np.asarray(a, dtype=float)
    bb = _np.asarray(b, dtype=float)
    try:
        return _np.linalg.solve(aa, bb).tolist()
    except _np.linalg.LinAlgError as exc:
        raise SingularMatrix(str(exc))


def _solve_python(a, b):
    n = len(a)
    if n == 0:
        return []
    m = len(b[0]) if b else 0
    aug = [list(a[i]) + list(b[i]) for i in range(n)]
    scale = max((abs(v) for row in a for v in row), default=0.0)
    floor = max(scale, 1.0) * 1e-14
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[pivot][col]) <= floor:
            raise SingularMatrix("zero pivot at column %d" % col)
        if pivot != col:
            aug[col], aug[pivot] = aug[pivot], aug[col]
        pv = aug[col][col]
        row = aug[col]
        for j in range(col, n + m):
            row[j] /= pv
        for r in range(n):
            if r == col:
                continue
            factor = aug[r][col]
            if factor == 0.0:
                continue
            rr = aug[r]
            for j in range(col, n + m):
                rr[j] -= factor * row[j]
    return [row[n:] for row in aug]


def solve(a, b):
    """Solve ``a x = b`` for matrix ``b``; returns a list of rows."""
    if not a:
        return []
    if not b:
        return [[] for _ in a]
    if _np is not None:
        return _solve_numpy(a, b)
    return _solve_python(a, b)


def solve_regularized(a, b, epsilon=1e-12):
    """Solve, adding a tiny diagonal conductance if the matrix is singular."""
    try:
        return solve(a, b)
    except SingularMatrix:
        n = len(a)
        fixed = [list(row) for row in a]
        for i in range(n):
            fixed[i][i] += epsilon
        return solve(fixed, b)


def effective_resistance_matrix(g, terminal_count):
    """Pairwise effective resistance for a grounded Laplacian ``g``.

    ``g`` is the T x T reduced conductance matrix of a connected net.  Node 0
    is grounded, the remaining nodes are solved once, and every pair is read
    from the resulting potential matrix.
    """
    t = terminal_count
    if t <= 1:
        return [[0.0] * t for _ in range(t)]
    if t == 2:
        # one unknown; avoid a generic solve for the common two-pin case
        diag = abs(g[0][0]) or abs(g[0][1]) or 1.0
        r = 1.0 / diag if diag else 0.0
        return [[0.0, r], [r, 0.0]]
    reduced = [row[1:] for row in g[1:]]
    out = [[0.0] * t for _ in range(t)]
    # Inject 1 A at i and extract 1 A at j; node 0 is the voltage reference.
    for i in range(t):
        for j in range(i + 1, t):
            rhs = [0.0] * (t - 1)
            if i > 0:
                rhs[i - 1] += 1.0
            if j > 0:
                rhs[j - 1] -= 1.0
            sol = solve_regularized(reduced, [[v] for v in rhs])
            potentials = [0.0] + [row[0] for row in sol]
            r = potentials[i] - potentials[j]
            if r < 0 and abs(r) < 1e-12:
                r = 0.0
            out[i][j] = out[j][i] = r
    return out


def elmore_resistance(g, node_caps, total_c, root=0):
    """Elmore-equivalent resistance from ``root`` to the distributed C."""
    n = len(g)
    if n <= 1 or total_c <= 0:
        return 0.0
    reduced = [row[1:] for row in g[1:]]
    inv = solve_regularized(reduced, identity(n - 1))
    # R_i0 = (L^-1)_ii for the grounded Laplacian
    acc = 0.0
    for node in range(1, n):
        acc += node_caps.get(node, 0.0) * inv[node - 1][node - 1]
    return acc / total_c


def is_positive_semidefinite(matrix, tolerance=1e-9):
    """Cheap symmetry + diagonal check used before accepting a C matrix."""
    n = len(matrix)
    for i in range(n):
        if matrix[i][i] < -tolerance:
            return False
        for j in range(i + 1, n):
            if abs(matrix[i][j] - matrix[j][i]) > tolerance:
                return False
    return True


def finite(value):
    return isinstance(value, (int, float)) and math.isfinite(value)
