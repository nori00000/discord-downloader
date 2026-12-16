"""Channel jobs continue on failure and resume completed paths."""

from discord_exporter.core.errors import ErrorCode
from discord_exporter.exporter import ExportError
from discord_exporter.jobs import run_channels


def test_failure_continues_and_resume_skips_completed(tmp_path):
    events = []
    calls = []

    def export(channel):
        calls.append(channel)
        if channel == 'bad':
            raise ExportError('temporary failure')
        path = tmp_path / f'{channel}.html'
        path.write_text('done')
        return path

    first = run_channels(['first', 'bad', 'last'], export, events.append)
    assert list(first.completed) == ['first', 'last']
    assert list(first.failed) == ['bad']
    assert calls == ['first', 'bad', 'last']

    calls.clear()
    second = run_channels(['first', 'bad', 'last'], export, events.append,
                          resume_paths=first.completed)
    assert calls == ['bad']
    assert list(second.completed) == ['first', 'last']
    assert [event.status for event in events[-4:]] == ['skipped', 'started', 'failed', 'skipped']


def test_cancel_does_not_count_in_flight_path(tmp_path):
    cancelled = [False]
    events = []

    def export(channel):
        cancelled[0] = True
        return tmp_path / 'incomplete.html'

    result = run_channels(['one', 'two'], export, events.append,
                          cancelled=lambda: cancelled[0])
    assert result.cancelled
    assert result.completed == {}
    assert [event.status for event in events] == ['started', 'cancelled']


def test_auth_error_stops_following_jobs():
    calls = []

    def export(channel):
        calls.append(channel)
        raise ExportError('HTTP 401', code=ErrorCode.AUTH)

    result = run_channels(['one', 'two'], export, lambda event: None)
    assert calls == ['one']
    assert result.auth_error is not None
