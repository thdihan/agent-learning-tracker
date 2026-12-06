import pytest

from learning_tracker.coverage import Coverage, TopicState, compute, delta
from learning_tracker.models import Mastery


def test_empty_goal_is_zero() -> None:
    assert compute([]) == Coverage(pct=0.0, hours_covered=0.0, hours_total=0.0)


def test_credits_per_level() -> None:
    for level, pct in [
        (Mastery.NOT_STARTED, 0),
        (Mastery.INTRODUCED, 30),
        (Mastery.PRACTICED, 65),
        (Mastery.APPLIED, 100),
    ]:
        assert compute([TopicState(4, level)]).pct == pct


def test_weighted_by_hours() -> None:
    # 10h applied + 30h not started = 25%, not 50%
    result = compute([TopicState(10, Mastery.APPLIED), TopicState(30, Mastery.NOT_STARTED)])
    assert result.pct == 25.0
    assert result.hours_covered == 10.0
    assert result.hours_total == 40.0


def test_adding_topics_lowers_percentage_but_not_hours() -> None:
    before = compute([TopicState(10, Mastery.APPLIED)])
    after = compute([TopicState(10, Mastery.APPLIED), TopicState(10, Mastery.NOT_STARTED)])
    assert delta(before, after) == -50.0
    assert after.hours_covered == before.hours_covered


def test_rejects_non_positive_weight() -> None:
    with pytest.raises(ValueError):
        compute([TopicState(0, Mastery.APPLIED)])
