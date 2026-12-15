"""Small independent checks for the experimental histogram forest."""
import numpy as np
import pytest

from detection_engine.advisory import screen
from detection_engine.research import fit_forest, predict


class FixedDraw:
    def integers(self, high, size):
        assert high == size
        return np.arange(size)

    def choice(self, columns, size, replace):
        assert not replace and size == int(len(columns)**0.5)
        return columns[::-1][:size]


@pytest.fixture
def fixed(monkeypatch):
    monkeypatch.setattr(np.random, "default_rng", lambda seed: FixedDraw())


def gini(y):
    return 1 - sum((list(y).count(c) / len(y))**2 for c in (0, 1))


def test_weighted_cart(fixed):
    # 65 ordered samples give exactly the 64 adjacent midpoint candidates.
    y = np.array([0]*7 + [1]*13 + [0]*45)
    x = np.arange(65.)[:, None]
    costs = {i: i*gini(y[:i]) + (65-i)*gini(y[i:]) for i in range(6, 60)}
    assert min(costs, key=costs.get) == 20
    trees, imp = fit_forest(x, y, 1, 1, 7)
    assert trees == [[[0, 19.5, 1, 2], [13/20], [0.]]]
    assert imp == [1.]
    assert fit_forest(x, y, 1, 2, 7)[0][0][1] == [0, 6.5, 2, 3]


def test_ties_and_subspace(fixed):
    y = np.array([0]*20 + [1]*25 + [0]*20)
    x = np.tile(np.arange(65.)[:, None], (1, 4))
    assert fit_forest(x, y, 1, 1, 0)[0][0][0] == [3, 19.5, 1, 2]
    x[:, 2:] = 1
    assert fit_forest(x, y, 1, 1, 0)[0] == [[[25/65]]]


@pytest.mark.parametrize("a,b", [(5, 6), (5, 8), (6, 6), (0, 20)])
def test_minimum_and_purity(fixed, a, b):
    y = np.array([0]*a + [1]*b)
    tree = fit_forest(y[:, None], y, 1, 9, 0)[0][0]
    if a == b:
        assert tree[1:] == [[0], [1]]
    else:
        assert tree == [[b/(a+b)]]


def test_bootstrap():
    y = np.arange(10) % 2
    rng = np.random.default_rng(72)
    draws = [rng.choice(10, 10, replace=True) for _ in range(4)]
    expected = [[[sum(int(y[i]) for i in draw)/10]] for draw in draws]
    assert any(t != [[.5]] for t in expected)
    for _ in range(2):
        assert fit_forest(y[:, None], y, 4, 2, 72)[0] == expected


def test_average_and_streak():
    scores = predict([[[0, 2, 1, 2], [.2], [.8]], [[.4]]], np.array([[2], [3]]))
    np.testing.assert_allclose(scores, [.3, .6])
    for score, interrupted, expected in [(.49, False, False), (.5, False, True), (.6, True, False)]:
        advice, _ = screen(False, True, score, .5, 1, interrupted)
        assert advice.hybrid_review == expected


@pytest.mark.parametrize("x,y,n,d,cols", [
    (np.nan, 1, 1, 1, None), (np.inf, 0, 1, 1, None), (1, 2, 1, 1, None),
    (1, .4, 1, 1, None), (1, 1, 0, 1, None), (1, 1, 1, -1, None),
    (1, 1, 1, 1, [-1]), (1, 1, 1, 1, [0, 0]),
])
def test_invalid_training(x, y, n, d, cols):
    with pytest.raises(ValueError):
        fit_forest(np.full((20, 1), x), np.full(20, y), n, d, 0, cols)


def test_extreme_midpoints(fixed):
    y = np.repeat([0, 1], 10)
    with np.errstate(all="raise"):
        trees, _ = fit_forest(np.where(y[:, None], 1.7e308, 1e308), y, 1, 1, 1)
    assert 1e308 <= trees[0][0][1] < 1.7e308


def test_batch_requires_imputation():
    with pytest.raises(ValueError):
        predict([[[0, 1, 1, 2], [0], [1]]], np.array([[np.nan]]))



def test_adjacent_float_split(fixed):
    lo = np.nextafter(1., 2.)
    hi = np.nextafter(lo, 2.)
    y = np.repeat([0, 1], 6)
    x = np.where(y[:, None], hi, lo)
    trees, _ = fit_forest(x, y, 1, 1, 0)
    assert trees[0][0] == [0, lo, 1, 2]
    np.testing.assert_equal(predict(trees, x), y)
