from cinebridge import tracker_stats


def test_tracker_stats_cache_and_negative_ttl():
    tracker_stats.clear_tracker_cache()
    first = "a" * 40
    second = "b" * 40
    calls = []

    def fake_fetch(info_hash):
        calls.append(info_hash)
        if info_hash == first:
            return {"seeders": 17, "leechers": 10, "source": "open.tracker.cl"}
        return None

    now = 100.0
    stats = tracker_stats.fetch_tracker_stats(
        [first, second, "not-a-hash"], now=lambda: now, fetcher=fake_fetch
    )
    assert stats == {first: {"seeders": 17, "leechers": 10, "source": "open.tracker.cl"}}
    assert calls == [first, second]

    stats = tracker_stats.fetch_tracker_stats([first, second], now=lambda: now, fetcher=fake_fetch)
    assert stats[first]["seeders"] == 17
    assert len(calls) == 2

    now += tracker_stats.NEGATIVE_TTL + 1
    tracker_stats.fetch_tracker_stats([first, second], now=lambda: now, fetcher=fake_fetch)
    assert calls == [first, second, second]
    tracker_stats.clear_tracker_cache()
