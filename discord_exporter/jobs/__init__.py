"""Sequential, resumable channel jobs shared by GUI and CLI."""

from .runner import JobEvent, JobResult, run_channels

__all__ = ["JobEvent", "JobResult", "run_channels"]
