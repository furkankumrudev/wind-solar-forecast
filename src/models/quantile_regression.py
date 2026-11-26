"""Linear quantile regression in numpy (no scipy or statsmodels in the environment).

Solves min_b sum_i rho_tau(y_i - x_i b) exactly as a linear program with the Frisch-Newton
interior point method of Koenker and Portnoy (1997), following Koenker's `lp_fnm` (the algorithm
of `rq.fit.fnb` in the R package quantreg). The LP is the dual
    max y'd  s.t.  X'd = (1 - tau) X'1,  0 <= d <= 1,
and the coefficients are minus its dual variables.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

BETA = 0.9995  # step damping
MAX_ITER = 100
TOL = 1e-8  # relative duality gap
# stall: the smallest relative gap of the last STALL_ITER iterations is not below
# (1 - STALL_TOL) times the smallest relative gap before them
STALL_ITER = 30
STALL_TOL = 1e-6
STATUSES = ("converged", "max_iter", "stalled", "nonfinite", "singular")


@dataclass
class QRResult:
    coef: np.ndarray
    iterations: int
    gap: float  # absolute duality gap
    converged: bool
    relative_gap: float = float("nan")  # gap / (1 + |objective|), compared with `tol`
    status: str = "converged"  # one of STATUSES; only "converged" has converged True


def _bound(x: np.ndarray, dx: np.ndarray) -> float:
    neg = dx < 0
    return float(np.min(-x[neg] / dx[neg])) if neg.any() else 1e20


def _finite(*arrays: np.ndarray | float) -> bool:
    return all(bool(np.isfinite(a).all()) for a in arrays)


def stalled(history: list[float], stall_iter: int = STALL_ITER, stall_tol: float = STALL_TOL
            ) -> bool:
    """True if the smallest relative gap of the last `stall_iter` iterations is not below
    (1 - stall_tol) times the smallest relative gap before them (history[0]: start value)."""
    if len(history) <= stall_iter:
        return False
    before = min(history[:-stall_iter])
    return min(history[-stall_iter:]) >= before - stall_tol * abs(before)


def fit(X: np.ndarray, y: np.ndarray, tau: float, max_iter: int = MAX_ITER,
        tol: float = TOL, stall_iter: int = STALL_ITER, trace: list[float] | None = None
        ) -> QRResult:
    """Coefficients of the tau-quantile regression of y on X (X includes the intercept).

    Stops when the relative gap reaches `tol` (status "converged"), at `max_iter` iterations
    ("max_iter"), when the relative gap stops improving ("stalled", see `stalled`), when an
    iterate would not be finite ("nonfinite") or when the Newton system is singular
    ("singular"). In the last two cases the last finite iterate is returned. Only "converged"
    counts as converged. Non-finite X or y raise ValueError. `trace`: if given, the relative
    gap of the start and of every accepted iteration is appended (diagnostics only)."""
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    if not _finite(X, y):
        raise ValueError("X and y must be finite")
    n = X.shape[0]
    A = X.T  # p x n
    c = -y
    u = np.ones(n)
    x = np.full(n, 1.0 - tau)
    b = A @ x
    s = u - x
    yd = np.linalg.lstsq(A.T, c, rcond=None)[0]
    r = c - A.T @ yd
    r = r + 0.001 * (r == 0)
    z = np.where(r > 0, r, 0.0)
    w = z - r
    gap = c @ x - yd @ b + w @ u
    history = [gap / (1 + abs(c @ x))]
    it = 0
    status = "max_iter"
    while it < max_iter and gap > tol * (1 + abs(c @ x)):
        with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
            try:
                q = 1.0 / (z / x + w / s)
                r = z - w
                AQA = (A * q) @ A.T
                rhs = q * r
                dy = np.linalg.solve(AQA, A @ rhs)
                dx = q * (A.T @ dy - r)
                ds = -dx
                dz = -z * (dx / x + 1)
                dw = -w * (ds / s + 1)
                fp = min(BETA * min(_bound(x, dx), _bound(s, ds)), 1.0)
                fd = min(BETA * min(_bound(w, dw), _bound(z, dz)), 1.0)
                if min(fp, fd) < 1:
                    mu = z @ x + w @ s
                    g = (z + fd * dz) @ (x + fp * dx) + (w + fd * dw) @ (s + fp * ds)
                    mu = mu * (g / mu) ** 3 / (2 * n)
                    dxdz = dx * dz
                    dsdw = ds * dw
                    xinv = 1 / x
                    sinv = 1 / s
                    xi = mu * (xinv - sinv)
                    rhs = rhs + q * (dxdz - dsdw - xi)
                    dy = np.linalg.solve(AQA, A @ rhs)
                    dx = q * (A.T @ dy + xi - r - dxdz + dsdw)
                    ds = -dx
                    dz = mu * xinv - z - xinv * z * dx - dxdz
                    dw = mu * sinv - w - sinv * w * ds - dsdw
                    fp = min(BETA * min(_bound(x, dx), _bound(s, ds)), 1.0)
                    fd = min(BETA * min(_bound(w, dw), _bound(z, dz)), 1.0)
            except np.linalg.LinAlgError:
                status = "singular"
                break
            x_n = x + fp * dx
            s_n = s + fp * ds
            yd_n = yd + fd * dy
            w_n = w + fd * dw
            z_n = z + fd * dz
            gap_n = c @ x_n - yd_n @ b + w_n @ u
        if not _finite(x_n, s_n, yd_n, w_n, z_n, gap_n):
            status = "nonfinite"
            break
        it += 1
        x, s, yd, w, z, gap = x_n, s_n, yd_n, w_n, z_n, gap_n
        history.append(gap / (1 + abs(c @ x)))
        if stalled(history, stall_iter):
            status = "stalled"
            break
    if trace is not None:
        trace.extend(float(v) for v in history)
    scale = 1 + abs(c @ x)
    converged = bool(gap <= tol * scale)
    return QRResult(-yd, it, float(gap), converged, float(gap / scale),
                    "converged" if converged else status)


def fit_exact(X: np.ndarray, y: np.ndarray, tau: float) -> np.ndarray:
    """Coefficients from the primal LP solved by HiGHS (scipy): min tau 1'u + (1 - tau) 1'v
    s.t. X b + u - v = y, u, v >= 0. Used only as a diagnostic reference (Deviation 1 of
    docs/TEST_PLAN.md); the models use `fit`."""
    from scipy import sparse
    from scipy.optimize import linprog

    n, p = X.shape
    c = np.concatenate([np.zeros(p), np.full(n, tau), np.full(n, 1.0 - tau)])
    A = sparse.hstack([sparse.csr_matrix(X), sparse.eye(n), -sparse.eye(n)]).tocsr()
    bounds = [(None, None)] * p + [(0, None)] * (2 * n)
    res = linprog(c, A_eq=A, b_eq=np.asarray(y, dtype=float), bounds=bounds, method="highs")
    if res.status != 0:
        raise RuntimeError(f"HiGHS status {res.status}: {res.message}")
    return res.x[:p]


def check_loss(y: np.ndarray, pred: np.ndarray, tau: float) -> float:
    """Sum of the quantile (check) loss."""
    e = np.asarray(y) - np.asarray(pred)
    return float(np.sum(np.maximum(tau * e, (tau - 1) * e)))
