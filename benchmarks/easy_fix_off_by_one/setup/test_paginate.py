from paginate import paginate, total_pages


def test_full_pages():
    items = list(range(10))
    assert paginate(items, 5, 1) == [0, 1, 2, 3, 4]
    assert paginate(items, 5, 2) == [5, 6, 7, 8, 9]


def test_partial_last_page():
    items = list(range(7))
    # page_size=3 -> pages: [0,1,2], [3,4,5], [6]
    assert paginate(items, 3, 3) == [6]


def test_middle_page():
    items = list(range(20))
    assert paginate(items, 4, 2) == [4, 5, 6, 7]


def test_total_pages():
    assert total_pages(10, 5) == 2
    assert total_pages(11, 5) == 3
    assert total_pages(0, 5) == 0


def test_invalid_args():
    try:
        paginate([1, 2, 3], 0, 1)
        assert False, "expected ValueError"
    except ValueError:
        pass
