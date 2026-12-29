#!/usr/bin/env python3
"""Standard-library check: is a story video due now?

One story a day from 25 Nov 2026 (every other day before that), at a different evening time each day
between 18:00 and 20:30 IST. From 30 Dec 2026 there are two a day: 12:45 IST and 20:15 IST.
A story is identified by a key: the date for the first story of the day, "DATE-2" for the second.
Tags: posted-story-KEY when done, story-fail-KEY-HHMM after a failed attempt (wait 40 minutes, at most 3 per key).
"""
import datetime as dt, hashlib, json, os, sys, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import due, plan

FIRST_DAY = dt.date(2026, 11, 24)
EVENING = (18, 0)          # earliest post time (single-story days)
SPREAD_MIN = 150           # ... up to 20:30 (checks run until 22:00, leaving time to retry)
RETRY_MIN, MAX_TRIES = 40, 3

DAILY_FROM = dt.date(2026, 11, 25)     # owner asked for a story every day
TWO_A_DAY_FROM = dt.date(2026, 12, 30)  # owner asked for two stories a day
TWO_A_DAY_TIMES = [dt.time(12, 45), dt.time(20, 15)]   # lunch-time and evening, IST

def key_day(key):
    return dt.date.fromisoformat(str(key)[:10])

def is_second(key):
    return str(key).endswith("-2")

def is_story_day(date):
    if date >= DAILY_FROM:
        return True
    return date >= FIRST_DAY and (date - FIRST_DAY).days % 2 == 0

def story_keys(date):
    """Keys of the stories due on a day, in posting order."""
    if date >= TWO_A_DAY_FROM:
        return [date.isoformat(), f"{date.isoformat()}-2"]
    return [date.isoformat()]

def story_index(key):
    """Position in the story sequence; language and topic rotate with it (even = Hindi).
    Accepts a date or a key. From 30 Dec the first story of a day is even (Hindi) and the second odd (English)."""
    date = key_day(key) if isinstance(key, str) else key
    if date >= TWO_A_DAY_FROM:
        return 2 * (1 + (date - DAILY_FROM).days) + (1 if isinstance(key, str) and is_second(key) else 0)
    if date >= DAILY_FROM:
        return 1 + (date - DAILY_FROM).days
    return (date - FIRST_DAY).days // 2

def story_time(date, part=0):
    if date >= TWO_A_DAY_FROM:
        return TWO_A_DAY_TIMES[part]
    h = int(hashlib.sha256(f"antarnaad-story-{date}".encode()).hexdigest(), 16)
    m = EVENING[0] * 60 + EVENING[1] + (h % (SPREAD_MIN // 5 + 1)) * 5
    return dt.time(m // 60, m % 60)

def _fails(key):
    prefix = f"refs/tags/story-fail-{key}-"
    try:
        refs = json.load(due._api("GET", f"git/matching-refs/tags/story-fail-{key}-"))
    except urllib.error.HTTPError:
        return []
    out = []
    for r in refs:
        rest = r["ref"][len(prefix):] if r["ref"].startswith(prefix) else ""
        if len(rest) == 4 and rest.isdigit():
            out.append(dt.time(int(rest[:2]), int(rest[2:])))
    return out

def due_key(now=None):
    """(key, why): the story to post now, or (None, why)."""
    now = now or dt.datetime.now(plan.IST)
    d = now.date()
    if not is_story_day(d):
        return None, "not a story day"
    why = "no story due yet"
    for key in story_keys(d):
        t = story_time(d, 1 if is_second(key) else 0)
        if now < dt.datetime.combine(d, t, tzinfo=now.tzinfo):
            why = f"next story at {t:%H:%M}"
            continue
        if due._tag_exists(f"posted-story-{key}"):
            why = f"{key} already posted"
            continue
        fails = _fails(key)
        if len(fails) >= MAX_TRIES:
            why = f"{key}: giving up after {len(fails)} failed attempts"
            continue
        if any(dt.timedelta(0) <= now - dt.datetime.combine(d, t2, tzinfo=now.tzinfo) < dt.timedelta(minutes=RETRY_MIN)
               for t2 in fails):
            why = "waiting after a failed attempt"
            continue
        return key, f"story due: {key} (time {t:%H:%M})"
    return None, why

def due_now(now=None):
    key, why = due_key(now)
    return key is not None, why

def mark_failed(key, sha=""):
    due._make_tag(f"story-fail-{key}-{dt.datetime.now(plan.IST):%H%M}", sha)

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--schedule":
        d = dt.datetime.now(plan.IST).date()
        for k in range(14):
            x = d + dt.timedelta(days=k)
            if is_story_day(x):
                for key in story_keys(x):
                    print(key, x.strftime("%a"), story_time(x, 1 if is_second(key) else 0).strftime("%H:%M"),
                          "hi" if story_index(key) % 2 == 0 else "en")
        sys.exit(0)
    key, why = due_key()
    print("story video due:", key is not None, "-", why)
    if os.environ.get("GITHUB_OUTPUT"):
        open(os.environ["GITHUB_OUTPUT"], "a").write(f"long={'yes' if key else ''}\n")
