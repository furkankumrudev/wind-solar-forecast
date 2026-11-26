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


@dataclass
class QRResult:
    coef: np.ndarray
    iterations: int
    gap: float  # absolute duality gap
    converged: bool
    relative_gap: float = float("nan")  # gap / (1 + |objective|), compared with `tol`


def _bound(x: np.ndarray, dx: np.ndarray) -> float:
    neg = dx < 0
    return float(np.min(-x[neg] / dx[neg])) if neg.any() else 1e20


def fit(X: np.ndarray, y: np.ndarray, tau: float, max_iter: int = MAX_ITER,
        tol: float = TOL) -> QRResult:
    """Coefficients of the tau-quantile regression of y on X (X includes the intercept)."""
    n = X.shape[0]
    A = X.T  # p x n
    c = -np.asarray(y, dtype=float)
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
    it = 0
    while it < max_iter and gap > tol * (1 + abs(c @ x)):
        it += 1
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
        x = x + fp * dx
        s = s + fp * ds
        yd = yd + fd * dy
        w = w + fd * dw
        z = z + fd * dz
        gap = c @ x - yd @ b + w @ u
    scale = 1 + abs(c @ x)
    return QRResult(-yd, it, float(gap), bool(gap <= tol * scale), float(gap / scale))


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
