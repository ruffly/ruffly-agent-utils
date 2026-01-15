"""Cron expression parsing and conversion for ruffly-scheduler."""

from datetime import datetime
from typing import Optional

from croniter import croniter


def validate_cron_expression(expr: str) -> tuple[bool, Optional[str]]:
    """
    Validate a cron expression.

    Returns (is_valid, error_message).
    """
    try:
        croniter(expr)
        return True, None
    except (ValueError, KeyError) as e:
        return False, str(e)


def get_next_run(expr: str, after: Optional[datetime] = None) -> datetime:
    """Get the next run time for a cron expression."""
    after = after or datetime.now()
    cron = croniter(expr, after)
    return cron.get_next(datetime)


def get_previous_run(expr: str, before: Optional[datetime] = None) -> datetime:
    """Get the previous run time for a cron expression."""
    before = before or datetime.now()
    cron = croniter(expr, before)
    return cron.get_prev(datetime)


def get_next_n_runs(expr: str, n: int, after: Optional[datetime] = None) -> list[datetime]:
    """Get the next N run times for a cron expression."""
    after = after or datetime.now()
    cron = croniter(expr, after)
    return [cron.get_next(datetime) for _ in range(n)]


def _is_wildcard(vals: list) -> bool:
    """Check if a cron field is a wildcard."""
    return vals == ["*"] or vals == ["*"]


def cron_to_launchd_intervals(expr: str) -> list[dict]:
    """
    Convert a cron expression to launchd StartCalendarInterval format.

    launchd uses keys: Minute, Hour, Day, Weekday, Month
    - Minute: 0-59
    - Hour: 0-23
    - Day: 1-31
    - Weekday: 0-6 (0=Sunday, unlike cron where 0 and 7 are Sunday)
    - Month: 1-12

    Returns a list of interval dictionaries.
    """
    cron = croniter(expr)

    # Get the expanded values for each field
    # croniter stores '*' as ['*'] for wildcards, or expanded lists for specific values
    minute_vals = list(cron.expanded[0])
    hour_vals = list(cron.expanded[1])
    day_vals = list(cron.expanded[2])
    month_vals = list(cron.expanded[3])
    weekday_vals = list(cron.expanded[4])

    # Check if we have wildcards (croniter uses ['*'] for wildcards)
    minute_wild = _is_wildcard(minute_vals)
    hour_wild = _is_wildcard(hour_vals)
    day_wild = _is_wildcard(day_vals)
    month_wild = _is_wildcard(month_vals)
    weekday_wild = _is_wildcard(weekday_vals)

    intervals = []

    # Handle common cases efficiently

    # Simple case: specific minute, specific hour, any day (e.g., "30 8 * * *")
    if not minute_wild and not hour_wild and day_wild and month_wild and weekday_wild:
        for hour in hour_vals:
            for minute in minute_vals:
                intervals.append({"Hour": hour, "Minute": minute})
        return intervals

    # Case: specific minute, specific hour, specific weekdays (e.g., "0 8 * * 1-5")
    if not minute_wild and not hour_wild and day_wild and month_wild and not weekday_wild:
        for weekday in weekday_vals:
            for hour in hour_vals:
                for minute in minute_vals:
                    # Convert cron weekday (0/7=Sun, 1=Mon) to launchd (0=Sun, 1=Mon)
                    launchd_weekday = weekday % 7
                    intervals.append({
                        "Hour": hour,
                        "Minute": minute,
                        "Weekday": launchd_weekday,
                    })
        return intervals

    # Case: specific minute, specific hour, specific day of month (e.g., "0 8 1 * *")
    if not minute_wild and not hour_wild and not day_wild and month_wild and weekday_wild:
        for day in day_vals:
            for hour in hour_vals:
                for minute in minute_vals:
                    intervals.append({
                        "Hour": hour,
                        "Minute": minute,
                        "Day": day,
                    })
        return intervals

    # Case: specific minute, specific hour, specific day, specific month
    if not minute_wild and not hour_wild and not day_wild and not month_wild and weekday_wild:
        for month in month_vals:
            for day in day_vals:
                for hour in hour_vals:
                    for minute in minute_vals:
                        intervals.append({
                            "Hour": hour,
                            "Minute": minute,
                            "Day": day,
                            "Month": month,
                        })
        return intervals

    # Fallback: Generate intervals for each combination
    # This can produce many intervals for complex expressions

    # If weekday is specified (not wild), use weekday-based intervals
    if not weekday_wild:
        for weekday in weekday_vals:
            for hour in hour_vals:
                for minute in minute_vals:
                    launchd_weekday = weekday % 7
                    interval = {
                        "Hour": hour,
                        "Minute": minute,
                        "Weekday": launchd_weekday,
                    }
                    if not month_wild:
                        for month in month_vals:
                            intervals.append({**interval, "Month": month})
                    else:
                        intervals.append(interval)
    # Otherwise use day-of-month based intervals
    elif not day_wild:
        for day in day_vals:
            for hour in hour_vals:
                for minute in minute_vals:
                    interval = {
                        "Hour": hour,
                        "Minute": minute,
                        "Day": day,
                    }
                    if not month_wild:
                        for month in month_vals:
                            intervals.append({**interval, "Month": month})
                    else:
                        intervals.append(interval)
    # Fallback for very simple patterns
    else:
        for hour in hour_vals:
            for minute in minute_vals:
                interval = {"Hour": hour, "Minute": minute}
                if not month_wild:
                    for month in month_vals:
                        intervals.append({**interval, "Month": month})
                else:
                    intervals.append(interval)

    return intervals


def describe_cron(expr: str) -> str:
    """
    Generate a human-readable description of a cron expression.

    Examples:
    - "0 8 * * *" -> "Daily at 8:00 AM"
    - "0 8 * * 1-5" -> "Weekdays at 8:00 AM"
    - "30 9 1 * *" -> "Monthly on day 1 at 9:30 AM"
    """
    try:
        cron = croniter(expr)
        minute_vals = list(cron.expanded[0])
        hour_vals = list(cron.expanded[1])
        day_vals = list(cron.expanded[2])
        month_vals = list(cron.expanded[3])
        weekday_vals = list(cron.expanded[4])

        # Check wildcards (croniter uses ['*'] for wildcards)
        minute_wild = _is_wildcard(minute_vals)
        hour_wild = _is_wildcard(hour_vals)
        day_wild = _is_wildcard(day_vals)
        month_wild = _is_wildcard(month_vals)
        weekday_wild = _is_wildcard(weekday_vals)

        parts = []

        # Frequency description
        if day_wild and month_wild and weekday_wild:
            if hour_wild and minute_wild:
                parts.append("Every minute")
            elif hour_wild:
                parts.append("Hourly")
            else:
                parts.append("Daily")
        elif not weekday_wild and day_wild:
            weekday_names = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
            if weekday_vals == [1, 2, 3, 4, 5]:
                parts.append("Weekdays")
            elif weekday_vals == [0, 6]:
                parts.append("Weekends")
            else:
                names = [weekday_names[w % 7] for w in weekday_vals]
                parts.append(", ".join(names))
        elif not day_wild:
            if len(day_vals) == 1:
                parts.append(f"Monthly on day {day_vals[0]}")
            else:
                parts.append(f"Monthly on days {', '.join(map(str, day_vals))}")

        # Time description
        if not hour_wild and not minute_wild:
            times = []
            for hour in hour_vals:
                for minute in minute_vals:
                    ampm = "AM" if hour < 12 else "PM"
                    display_hour = hour % 12 or 12
                    times.append(f"{display_hour}:{minute:02d} {ampm}")
            if len(times) <= 3:
                parts.append(f"at {', '.join(times)}")
            else:
                parts.append(f"at {len(times)} times daily")

        return " ".join(parts) if parts else expr

    except Exception:
        return expr
