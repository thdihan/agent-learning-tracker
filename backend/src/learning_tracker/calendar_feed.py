"""A read-only calendar feed (.ics) of the learner's day plans, target dates and revisions.

Calendar apps subscribe to a private link, ``/calendar/<key>.ics``. The key is random, belongs to
one account (``auth.CalendarKey``, stored only hashed) and is the only thing that guards the feed,
so the learner can reset or turn it off in Settings. The feed is built from the account's own
data space on every request; nothing is written back.

Events:
- each day plan from 30 days back: blocks with a start time as timed events (in the learner's
  time zone, sent as UTC), the rest of the plan as one all-day event;
- target dates of goals, and of active goals' modules and active focuses, as all-day events;
- revisions due in the next week, as one all-day "Revise: N topics" event a day (overdue ones today).
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlmodel import Session, col, select

from . import revision, services
from .models import BlockStatus, DailyPlan, Focus, FocusStatus, Module, PlanBlock

PAST_DAYS = 30
PRODID = "-//Learning Tracker//Calendar feed//EN"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\n").replace("\n", "\\n")


def _fold(line: str) -> list[str]:
    """Lines longer than 75 octets continue on the next line after a space (RFC 5545 3.1)."""
    out: list[str] = []
    data = line.encode()
    while len(data) > 75:
        cut = 75 if not out else 74
        while cut > 0 and (data[cut] & 0xC0) == 0x80:  # never split a UTF-8 character
            cut -= 1
        out.append(data[:cut].decode())
        data = data[cut:]
    out.append(data.decode())
    return [out[0], *(" " + x for x in out[1:])]


def _stamp(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _day(d: date) -> str:
    return d.strftime("%Y%m%d")


class _Feed:
    def __init__(self) -> None:
        self.lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN"]
        self.lines += ["X-WR-CALNAME:Learning Tracker", "REFRESH-INTERVAL;VALUE=DURATION:PT1H"]
        self.now = _stamp(datetime.now(UTC))

    def event(self, uid: str, summary: str, start: date | datetime, *, minutes: int = 0, description: str = "") -> None:
        self.lines += ["BEGIN:VEVENT", f"UID:{uid}@learning-tracker", f"DTSTAMP:{self.now}"]
        if isinstance(start, datetime):
            self.lines += [f"DTSTART:{_stamp(start)}", f"DTEND:{_stamp(start + timedelta(minutes=max(minutes, 1)))}"]
        else:
            self.lines += [f"DTSTART;VALUE=DATE:{_day(start)}", f"DTEND;VALUE=DATE:{_day(start + timedelta(days=1))}"]
            self.lines.append("TRANSP:TRANSPARENT")  # a deadline does not make the learner busy
        self.lines.append(f"SUMMARY:{_escape(summary)}")
        if description:
            self.lines.append(f"DESCRIPTION:{_escape(description)}")
        self.lines.append("END:VEVENT")

    def text(self) -> str:
        lines = [*self.lines, "END:VCALENDAR"]
        return "\r\n".join(x for line in lines for x in _fold(line)) + "\r\n"


def _start(day: date, hhmm: str, tz: ZoneInfo) -> datetime | None:
    try:
        hour, minute = (int(x) for x in hhmm.split(":"))
        return datetime.combine(day, time(hour, minute), tzinfo=tz)
    except ValueError:
        return None


def build(s: Session) -> str:
    """The whole feed for the data space the request runs in."""
    feed = _Feed()
    tz = ZoneInfo(services.get_profile(s).timezone)
    today = services.today(s)
    goals = {g.id: g for g in services.list_goals(s) if g.status == "active"}

    plans = s.exec(
        select(DailyPlan)
        .where(col(DailyPlan.goal_id).in_(list(goals)), DailyPlan.day >= today - timedelta(days=PAST_DAYS))
        .order_by(col(DailyPlan.day))
    ).all()
    for plan in plans:
        goal = goals[plan.goal_id]
        blocks = s.exec(select(PlanBlock).where(PlanBlock.plan_id == plan.id).order_by(col(PlanBlock.position))).all()
        untimed: list[PlanBlock] = []
        for b in blocks:
            start = _start(plan.day, b.start, tz) if b.start else None
            if start is None:
                untimed.append(b)
                continue
            mark = {BlockStatus.DONE.value: "Done: ", BlockStatus.SKIPPED.value: "Skipped: "}.get(b.status, "")
            steps = "\n".join(f"- {x}" for x in b.steps)
            feed.event(
                f"block-{b.id}",
                f"{mark}{b.title}",
                start,
                minutes=b.minutes,
                description=f"{goal.title} · {b.mode.value}, {b.minutes} min\n{steps}".strip(),
            )
        if untimed:
            minutes = sum(b.minutes for b in untimed)
            lines = "\n".join(f"- {b.title} ({b.minutes} min)" for b in untimed)
            feed.event(
                f"plan-{plan.id}",
                f"Study {goal.title}: {len(untimed)} block{'s' if len(untimed) != 1 else ''}, {minutes} min",
                plan.day,
                description=f"{plan.summary}\n{lines}".strip(),
            )

    for goal in services.list_goals(s):  # a draft's target date counts too
        if goal.target_date:
            feed.event(f"goal-{goal.id}-target", f"Target: {goal.title}", goal.target_date)
    modules = s.exec(
        select(Module).where(
            col(Module.goal_id).in_(list(goals)), col(Module.removed).is_(False), col(Module.target_date).is_not(None)
        )
    ).all()
    for m in modules:
        if m.target_date:
            feed.event(
                f"module-{m.id}-target", f"Module due: {m.title}", m.target_date, description=goals[m.goal_id].title
            )
    focuses = s.exec(
        select(Focus).where(
            col(Focus.goal_id).in_(list(goals)),
            Focus.status == FocusStatus.ACTIVE.value,
            col(Focus.target_date).is_not(None),
        )
    ).all()
    for f in focuses:
        if f.target_date:
            feed.event(
                f"focus-{f.id}-target", f"Focus due: {f.title}", f.target_date, description=goals[f.goal_id].title
            )

    queue = revision.queue(s)
    by_day: dict[date, list[str]] = {}
    for r in [*queue["due"], *queue["upcoming"]]:
        by_day.setdefault(max(date.fromisoformat(r["due"]), today), []).append(r["title"])
    for day, titles in sorted(by_day.items()):
        feed.event(
            f"revise-{day.isoformat()}",
            f"Revise: {len(titles)} topic{'s' if len(titles) != 1 else ''}",
            day,
            description="\n".join(f"- {t}" for t in titles),
        )
    return feed.text()
