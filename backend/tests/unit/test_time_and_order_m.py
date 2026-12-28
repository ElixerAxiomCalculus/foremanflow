import numpy as np
import pytest

from app.analysis.engine.dynamic import dynamic_stoned, order_m

X = np.array([[1.0], [2.0], [3.0], [0.1]])
Y = np.array([[5.0], [5.0], [5.0], [1.0]])


# With costs 1, 2, 3 the lowest of m draws is 2 for m=1 and 14/9 for m=2 on average; the small firm does not count.
@pytest.mark.parametrize(("m", "expected"), [(1, 1.0), (2, 7 / 9), (200, 0.5)])
def test_order_m_matches_the_hand_calculation(m, expected):
    score = order_m(np.array([2.0]), np.array([5.0]), X, Y, m=m, count=20000, seed=3)
    assert score == pytest.approx(expected, abs=0.01)


def test_order_m_without_a_comparable_firm_gives_no_score():
    assert np.isnan(order_m(np.array([2.0]), np.array([9.0]), X, Y))


def test_dynamic_stoned_finds_the_planted_trend_and_the_laggard():
    rng = np.random.default_rng(5)
    firms, years, inputs, output = [], [], [], []
    for i in range(12):
        gap = 0.4 if i == 0 else 0.0
        for t in range(4):
            x = rng.uniform(1, 10)
            firms.append(f"f{i}")
            years.append(2020 + t)
            inputs.append([x])
            output.append(x**0.5 * np.exp(0.06 * t - gap))
    found = dynamic_stoned(inputs, output, firms, years)
    assert found["trend"] == pytest.approx(0.06, abs=0.02)
    average = {name: np.mean(path["efficiency"]) for name, path in found["paths"].items()}
    assert min(average, key=average.get) == "f0"
    assert average["f0"] == pytest.approx(1 / 1.4, abs=0.08)
    assert found["paths"]["f3"]["years"] == [2020, 2021, 2022, 2023]
