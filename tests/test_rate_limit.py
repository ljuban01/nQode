from expense_pipeline.rate_limit import RateLimiter


class FakeTime:
    def __init__(self):
        self.now = 0.0

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_never_exceeds_limit_in_any_window():
    time = FakeTime()
    limiter = RateLimiter(14, 60, time.clock, time.sleep)
    starts = []
    for _ in range(40):
        limiter.acquire()
        starts.append(time.now)
    assert starts[13] == 0
    assert all(b - a >= 60 for a, b in zip(starts, starts[14:]))


def test_pause_holds_back_the_next_call():
    time = FakeTime()
    limiter = RateLimiter(5, 60, time.clock, time.sleep)
    limiter.pause(37)
    limiter.acquire()
    assert time.now == 37
