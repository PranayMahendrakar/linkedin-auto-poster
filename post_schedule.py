"""
Decide whether the poster should post now, by the clock in India.

GitHub starts scheduled runs late (by hours on busy days) and sometimes skips
them, so post.yml wakes up every 20 minutes and asks this script. One post a
week:

    Tuesday 09:00 IST  the week's post, sent on the first wake-up after it

The week's post is due until something has been posted since Tuesday 09:00,
so a late run still posts and a week never gets two posts. If no wake-up
lands on Tuesday, the post goes out the next morning instead. Nothing is
posted between midnight and 09:00 IST, so a late post never goes out at 1 AM.

To change the day or time, edit POST_WEEKDAY and POST_TIME below.

    python post_schedule.py    # prints the decision; sets the step output due=true/false

Standard library only, so it runs before anything is installed.
"""

import json
import os
from datetime import datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "IST")
POST_WEEKDAY = 1          # Tuesday (Monday is 0, Sunday is 6)
POST_TIME = time(9, 0)    # IST
PROGRESS_FILE = "post_progress.json"


def parse_time(value):
    """last_posted_at as an aware datetime, or None.

    Entries written before this script existed have no offset; they came from
    datetime.now() on a GitHub runner, which runs in UTC.
    """
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def current_slot(now):
    """Start of the most recent weekly slot at or before `now`."""
    now = now.astimezone(IST)
    days_back = (now.weekday() - POST_WEEKDAY) % 7
    slot = datetime.combine(now.date() - timedelta(days=days_back), POST_TIME, tzinfo=IST)
    if slot > now:
        slot -= timedelta(days=7)
    return slot


def is_due(now, last_posted):
    """(due, reason) for a run at `now` when the last post went out at `last_posted`."""
    now = now.astimezone(IST)
    slot = current_slot(now)
    if last_posted is not None and last_posted >= slot:
        sent = last_posted.astimezone(IST)
        return False, f"the post for {slot:%a %d %b %H:%M} IST already went out on {sent:%a %d %b at %H:%M} IST"
    if now.time() < POST_TIME:
        return False, f"the week's post waits for {POST_TIME:%H:%M} IST; nothing goes out overnight"
    return True, f"the post for {slot:%a %d %b %H:%M} IST is due"


def main():
    last_posted = None
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, encoding="utf-8") as f:
            last_posted = parse_time(json.load(f).get("last_posted_at"))

    now = datetime.now(timezone.utc)
    due, reason = is_due(now, last_posted)
    print(f"{now.astimezone(IST):%Y-%m-%d %H:%M} IST: {'posting' if due else 'nothing to do'} ({reason}).")

    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as f:
            f.write(f"due={'true' if due else 'false'}\n")


if __name__ == "__main__":
    main()
