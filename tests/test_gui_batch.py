"""Batch cancellation must stop before another channel and never count a cancelled file."""

import queue

from discord_exporter import gui
from discord_exporter.exporter import ExportOptions


def test_cancelled_batch_stops_and_does_not_report_success(monkeypatch, tmp_path):
    app = gui.DiscordExporterGUI.__new__(gui.DiscordExporterGUI)
    app.config = object()
    app.is_running = True
    app._batch_cancel = False
    app._batch_channel_ids = ["first", "second"]
    app._batch_current = 0
    app._batch_total = 2
    app._batch_completed_paths = []
    app.log_queue = queue.Queue()
    app._build_export_options_for_channel = lambda channel: ExportOptions(channel_id=channel)
    calls = []

    class FakeExporter:
        def __init__(self, config):
            pass

        def reset(self):
            pass

        def export_channel(self, options, callback):
            calls.append(options.channel_id)
            app._batch_cancel = True
            return tmp_path / "%C.html"

        def is_cancelled(self):
            return False

    monkeypatch.setattr(gui, "Exporter", FakeExporter)
    app._run_batch_export()

    assert calls == ["first"]
    assert app._batch_completed_paths == []
    events = list(app.log_queue.queue)
    assert events[-1] == {"type": "cancelled"}
    assert not any(isinstance(event, dict) and event.get("type") == "batch_complete"
                   for event in events)


def test_stop_sets_batch_cancel_before_process_exists():
    app = gui.DiscordExporterGUI.__new__(gui.DiscordExporterGUI)
    app.is_running = True
    app.exporter = None
    app._batch_cancel = False
    app._log = lambda *args: None
    app.lbl_status = type("Status", (), {"config": lambda self, **kw: None})()
    app.btn_stop = type("Button", (), {"config": lambda self, **kw: None})()
    app._on_stop()
    assert app._batch_cancel
