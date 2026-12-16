"""Token dialog validates a normalized token before writing any config."""

from discord_exporter import gui
from discord_exporter.core.errors import ErrorCode
from discord_exporter.exporter import ExportError


def test_normalize_token_input():
    assert gui.normalize_token_input(' authorization: "sample-token" ') == 'sample-token'
    assert gui.normalize_token_input("Bearer 'sample-token'") == 'sample-token'


def _dialog(monkeypatch, exporter_class):
    saved = []
    events = []

    class Widget:
        def config(self, **kwargs):
            events.append(kwargs)

    class Config:
        def get_dce_path(self):
            return '/fake/dce'

        def set_token(self, token):
            saved.append(token)

    class Parent:
        def after(self, delay, callback):
            callback()

    class Top:
        def winfo_exists(self):
            return True

        def destroy(self):
            events.append('destroyed')

    dialog = gui.TokenDialog.__new__(gui.TokenDialog)
    dialog.config = Config()
    dialog.parent = Parent()
    dialog.top = Top()
    dialog.ent_token = type('Entry', (), {'get': lambda self: 'authorization: "sample-token"'})()
    dialog.btn_save = Widget()
    dialog.lbl_validation = Widget()
    dialog.was_saved = False

    class ImmediateThread:
        def __init__(self, target, daemon):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(gui.threading, 'Thread', ImmediateThread)
    monkeypatch.setattr(gui, 'Exporter', exporter_class)
    monkeypatch.setattr(gui.messagebox, 'showinfo', lambda *args, **kw: events.append(args))
    monkeypatch.setattr(gui.messagebox, 'showerror', lambda *args, **kw: events.append(args))
    return dialog, saved, events


def test_valid_token_is_saved_after_guilds(monkeypatch):
    class FakeExporter:
        def __init__(self, config):
            pass

        def list_guilds(self):
            return '123456789012345678 | Server\n'

    dialog, saved, events = _dialog(monkeypatch, FakeExporter)
    dialog._on_save()
    assert saved == ['sample-token']
    assert dialog.was_saved
    assert ('토큰 확인', '로그인됨: 서버 1개') in events


def test_auth_failure_keeps_dialog_and_does_not_save(monkeypatch):
    class FakeExporter:
        def __init__(self, config):
            pass

        def list_guilds(self):
            raise ExportError('HTTP 401 Unauthorized', ErrorCode.AUTH)

    dialog, saved, events = _dialog(monkeypatch, FakeExporter)
    dialog._on_save()
    assert saved == []
    assert not dialog.was_saved
    assert 'destroyed' not in events
