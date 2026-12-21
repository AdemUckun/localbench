import pytest
from stats import median, mean


def test_mean():
    assert mean([1, 2, 3]) == 2


def test_median_odd():
    assert median([3, 1, 2]) == 2


def test_median_even():
    assert median([1, 2, 3, 4]) == 2.5


def test_median_single():
    assert median([5]) == 5


def test_median_unsorted_negatives():
    assert median([-5, 10, 0, -1]) == -0.5


def test_median_empty_raises():
    with pytest.raises(ValueError):
        median([])
