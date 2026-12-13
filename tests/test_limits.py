"""Rate limiter for shared links: per visitor, per bucket, sliding window."""
import pytest

from homefix.limits import Limiter, RateLimited, visitor


def test_limit_per_visitor_and_window():
    lim = Limiter()
    for i in range(3):
        lim.hit("ikea", "1.2.3.4", limit=3, window_s=600, now=1000 + i)
    with pytest.raises(RateLimited) as e:
        lim.hit("ikea", "1.2.3.4", limit=3, window_s=600, now=1010)
    assert e.value.wait_minutes == 10
    lim.hit("ikea", "5.6.7.8", limit=3, window_s=600, now=1010)          # another visitor is not affected
    lim.hit("upload", "1.2.3.4", limit=3, window_s=600, now=1010)        # nor another bucket
    lim.hit("ikea", "1.2.3.4", limit=3, window_s=600, now=1000 + 601)    # the window slides


def test_visitor_behind_cloudflare():
    assert visitor({"cf-connecting-ip": "203.0.113.9"}, "127.0.0.1") == "203.0.113.9"
    assert visitor({"x-forwarded-for": "198.51.100.4, 10.0.0.1"}, "127.0.0.1") == "198.51.100.4"
    assert visitor({}, "127.0.0.1") == "127.0.0.1"
