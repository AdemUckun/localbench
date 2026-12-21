def paginate(items, page_size, page):
    """Return the slice of `items` corresponding to 1-indexed `page`,
    where each page has up to `page_size` items."""
    if page_size <= 0:
        raise ValueError("page_size must be positive")
    if page < 1:
        raise ValueError("page must be >= 1")

    start = (page - 1) * page_size
    # BUG: this drops the last item of the final page when the item count
    # is not an exact multiple of page_size.
    end = start + page_size - 1
    return items[start:end]


def total_pages(item_count, page_size):
    if page_size <= 0:
        raise ValueError("page_size must be positive")
    if item_count == 0:
        return 0
    return (item_count + page_size - 1) // page_size
