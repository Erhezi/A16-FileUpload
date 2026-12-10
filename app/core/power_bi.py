"""
When a load should show in Power BI, from a module's power_bi settings.
"""
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from app.utils.timezone import now_eastern


@dataclass(frozen=True)
class PowerBiSchedule:
    """
    Scheduled Power BI dataset refreshes (Eastern), used to estimate when a load shows.

    Refreshes run every `interval` from `first_refresh` to `last_refresh` each day.
    A load must finish `lead` before a refresh to be picked up by it, and the
    report shows the new numbers `publish_delay` after that refresh starts.
    """
    first_refresh: time
    last_refresh: time
    interval: timedelta
    publish_delay: timedelta
    lead: timedelta

    @classmethod
    def from_settings(cls, settings):
        """Build from a power_bi block. Raises ValueError for a schedule that cannot work."""
        schedule = cls(
            first_refresh=_clock(settings.get('first_refresh', '09:00')),
            last_refresh=_clock(settings.get('last_refresh', '17:00')),
            interval=timedelta(minutes=int(settings.get('interval_minutes', 120))),
            publish_delay=timedelta(minutes=int(settings.get('publish_minutes', 15))),
            lead=timedelta(minutes=int(settings.get('lead_minutes', 5))),
        )
        if (schedule.interval <= timedelta(0) or schedule.first_refresh > schedule.last_refresh
                or schedule.publish_delay < timedelta(0) or schedule.lead < timedelta(0)):
            raise ValueError('Invalid power_bi refresh schedule settings.')
        return schedule

    def estimate(self, finished_at):
        """Return the refresh that picks up a load finished at `finished_at`, and when it shows."""
        eastern = now_eastern().tzinfo
        if finished_at.tzinfo is None:  # Stored event times are naive Eastern.
            finished_at = finished_at.replace(tzinfo=eastern)
        finished_at = finished_at.astimezone(eastern)

        earliest = finished_at + self.lead
        day = earliest.date()
        while True:
            first = datetime.combine(day, self.first_refresh, tzinfo=eastern)
            last = datetime.combine(day, self.last_refresh, tzinfo=eastern)
            if earliest <= last:
                steps = max(0, -((first - earliest) // self.interval))  # ceiling division
                refresh_at = first + steps * self.interval
                if refresh_at <= last:
                    break
            day += timedelta(days=1)

        return {
            'finished_at': finished_at.isoformat(),
            'refresh_at': refresh_at.isoformat(),
            'visible_at': (refresh_at + self.publish_delay).isoformat(),
        }

    def describe(self):
        every = 'hour' if self.interval == timedelta(hours=1) else _span(self.interval)
        return (
            f'Power BI refreshes every {every} from {_clock_text(self.first_refresh)} '
            f'to {_clock_text(self.last_refresh)} ET and takes about {_span(self.publish_delay)} to publish. '
            f'A load must finish {_span(self.lead)} before a refresh to be included.'
        )


def _clock(value):
    try:
        return datetime.strptime(str(value).strip(), '%H:%M').time()
    except ValueError as exc:
        raise ValueError(f'Power BI refresh times must be 24-hour HH:MM, got {value!r}.') from exc


def _clock_text(value):
    return value.strftime('%I:%M %p').lstrip('0')


def _span(delta):
    minutes = int(delta.total_seconds() // 60)
    if minutes and minutes % 60 == 0:
        hours = minutes // 60
        return f'{hours} hour' if hours == 1 else f'{hours} hours'
    return f'{minutes} minutes'
