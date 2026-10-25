"""Tests for src.models.quantile_regression (exact LP solution checked by enumeration)."""

from __future__ import annotations

import itertools

import numpy as np

from src.models import quantile_regression as qr


def test_intercept_only_gives_sample_quantile() -> None:
    y = np.random.default_rng(0).normal(size=101)
    r = qr.fit(np.ones((101, 1)), y, 0.3)
    assert r.converged and np.isclose(r.coef[0], np.sort(y)[30], atol=1e-6)


def test_matches_best_vertex_solution() -> None:
    rng = np.random.default_rng(1)
    X = np.column_stack([np.ones(14), rng.uniform(0, 5, 14)])
    y = 1 + 2 * X[:, 1] + rng.standard_t(3, 14)
    for tau in (0.1, 0.5, 0.9):
        r = qr.fit(X, y, tau)
        best = min(qr.check_loss(y, X @ np.linalg.solve(X[list(i)], y[list(i)]), tau)
                   for i in itertools.combinations(range(14), 2))
        assert qr.check_loss(y, X @ r.coef, tau) <= best + 1e-6


def test_recovers_linear_quantiles() -> None:
    rng = np.random.default_rng(2)
    x = rng.uniform(0, 1, 5000)
    y = 2 + 3 * x + rng.uniform(-1, 1, 5000)  # tau-quantile: 2 + 3x + (2 tau - 1)
    X = np.column_stack([np.ones_like(x), x])
    for tau in (0.1, 0.9):
        r = qr.fit(X, y, tau)
        assert np.allclose(r.coef, [2 + 2 * tau - 1, 3], atol=0.1)
