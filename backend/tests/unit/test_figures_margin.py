"""The margin for another processor covers the SFA search and nothing else."""

from scripts.synthetic_figures import differences


def moved(path: str, by: float, near: bool = True) -> bool:
    return bool(differences({path: {"score": 0.5}}, {path: {"score": 0.5 + by}}, near=near))


def test_only_the_sfa_search_has_a_wider_margin():
    assert not moved("sfa", 0.008)
    assert moved("sfa", 0.03)
    assert moved("stoned", 0.0001)
    assert not moved("stoned", 1e-8)


def test_without_the_margin_every_digit_counts():
    assert moved("sfa", 1e-12, near=False)
