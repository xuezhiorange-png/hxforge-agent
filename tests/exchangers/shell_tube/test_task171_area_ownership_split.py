"""TASK171 area ownership must close the admitted native total exactly."""

from fractions import Fraction

from hexagent.exchangers.shell_tube.task173_integrated_sizing.candidate_materialization import (
    _split_owned_area,
)


def test_uneven_baffle_span_keeps_exact_native_area_total() -> None:
    total = Fraction("52.123")
    bounds = [Fraction(0), Fraction("1.1"), Fraction("2.7"), Fraction("5.4")]
    shares = _split_owned_area(total, bounds)
    assert sum(shares, Fraction(0)) == total
    assert all(share > 0 for share in shares)
    assert len(shares) == 3
