"""Phase 3M Part 3: the autostart supervisor restarts a failed backend, within limits."""

from __future__ import annotations

from app.ops.supervise import MAX_RESTARTS, RESTART_DELAY_S, WINDOW_S, supervise


class Fake:
    def __init__(self, codes: list[int]) -> None:
        self.codes = codes
        self.now = 0.0
        self.notes: list[str] = []
        self.sleeps: list[float] = []
        self.runtime = 5.0  # how long each backend run lasts before it stops

    def start(self) -> int:
        self.now += self.runtime
        return self.codes.pop(0)

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def clock(self) -> float:
        return self.now


def _run(fake: Fake) -> int:
    return supervise(fake.start, fake.notes.append, sleep=fake.sleep, clock=fake.clock)


def test_a_clean_stop_is_not_restarted() -> None:
    fake = Fake([0])
    assert _run(fake) == 0
    assert fake.sleeps == [] and fake.notes == ["start", "stopped (exit code 0)"]


def test_a_crash_is_restarted_after_a_minute() -> None:
    fake = Fake([1, 0])
    assert _run(fake) == 0
    assert fake.sleeps == [RESTART_DELAY_S]
    assert fake.notes.count("start") == 2


def test_it_gives_up_after_three_restarts_in_ten_minutes() -> None:
    fake = Fake([1] * 10)
    assert _run(fake) == 1
    assert len(fake.sleeps) == MAX_RESTARTS  # 3 restarts, then it stops trying
    assert fake.notes[-1].startswith("stopped with exit code 1; 3 restarts already")


def test_rare_crashes_keep_being_restarted() -> None:
    fake = Fake([1, 1, 1, 1, 1, 0])
    fake.runtime = WINDOW_S  # each run lasted 10 minutes: older restarts no longer count
    assert _run(fake) == 0
    assert len(fake.sleeps) == 5
