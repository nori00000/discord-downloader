"""Run channel exports sequentially and report each outcome."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from ..core.errors import ErrorCode
from ..exporter import ExportCancelled


@dataclass(frozen=True)
class JobEvent:
    channel_id: str
    index: int
    total: int
    status: str  # started, completed, skipped, failed, cancelled
    path: Optional[Path] = None
    error: Optional[Exception] = None


@dataclass
class JobResult:
    completed: dict[str, Path] = field(default_factory=dict)
    failed: dict[str, Exception] = field(default_factory=dict)
    cancelled: bool = False
    auth_error: Optional[Exception] = None


def run_channels(
    channel_ids: Iterable[str],
    export: Callable[[str], Path],
    on_event: Callable[[JobEvent], None],
    cancelled: Callable[[], bool] = lambda: False,
    resume_paths: Optional[dict[str, Path]] = None,
) -> JobResult:
    """Continue after per-channel failures; stop on cancellation or bad credentials."""
    channels = list(channel_ids)
    result = JobResult()
    previous = resume_paths or {}
    total = len(channels)

    for index, channel_id in enumerate(channels, 1):
        if cancelled():
            result.cancelled = True
            on_event(JobEvent(channel_id, index, total, "cancelled"))
            break
        path = previous.get(channel_id)
        if path is not None and Path(path).exists():
            result.completed[channel_id] = Path(path)
            on_event(JobEvent(channel_id, index, total, "skipped", path=Path(path)))
            continue

        on_event(JobEvent(channel_id, index, total, "started"))
        try:
            path = export(channel_id)
            if cancelled():
                result.cancelled = True
                on_event(JobEvent(channel_id, index, total, "cancelled"))
                break
        except Exception as exc:
            if isinstance(exc, ExportCancelled):
                result.cancelled = True
                on_event(JobEvent(channel_id, index, total, "cancelled"))
                break
            result.failed[channel_id] = exc
            on_event(JobEvent(channel_id, index, total, "failed", error=exc))
            if getattr(exc, 'code', None) == ErrorCode.AUTH:
                result.auth_error = exc
                break
            continue

        result.completed[channel_id] = Path(path)
        on_event(JobEvent(channel_id, index, total, "completed", path=Path(path)))

    return result
