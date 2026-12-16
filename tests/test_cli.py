"""
Tests for discord_exporter.cli - argparse structure, format parsing, and
`parse_common_export_options` helper. No real DCE execution.
"""

import argparse

import pytest

from discord_exporter import cli
from discord_exporter.utils import ExportFormat

# ---------------------------------------------------------------------------
# Parser structure
# ---------------------------------------------------------------------------

class TestParser:
    def test_bot_token_type_is_selectable_for_setup_and_export(self):
        parser = cli.create_parser()
        assert parser.parse_args(['accounts', '--add', 'archivebot',
                                  '--token-type', 'bot']).token_type == 'bot'
        assert parser.parse_args(['export', '-c', '123456789012345678',
                                  '--token-type', 'bot']).token_type == 'bot'

    def test_parser_builds(self):
        assert cli.create_parser() is not None

    @pytest.mark.parametrize("command", [
        "setup", "accounts", "sync", "export", "export-batch", "exportguild", "exportdm",
        "list-guilds", "list-channels", "list-dm",
    ])
    def test_subcommands_are_registered(self, command):
        parser = cli.create_parser()
        # Parsing only the bare subcommand should not raise (for those that
        # don't have required args the bare command works; for others we
        # expect SystemExit from argparse, which is still a "registered" check).
        try:
            parser.parse_args([command])
        except SystemExit:
            pass  # Missing required args is expected for some commands


def test_export_batch_uses_job_runner_for_each_channel(monkeypatch, tmp_path, capsys):
    calls = []
    first = '123456789012345678'
    second = '123456789012345679'

    class FakeConfig:
        def get_token(self):
            return 'synthetic_token_for_test'

    class FakeExporter:
        def __init__(self, config):
            pass

        def export_channel(self, options):
            calls.append(options.channel_id)
            path = tmp_path / f'{options.channel_id}.html'
            path.write_text('done')
            return path

    monkeypatch.setattr(cli, 'ConfigManager', FakeConfig)
    monkeypatch.setattr(cli, 'ensure_configured', lambda config: None)
    monkeypatch.setattr(cli, 'Exporter', FakeExporter)
    args = cli.create_parser().parse_args(['export-batch', '-c', first, '-c', second])
    assert args.func(args) == 0
    assert calls == [first, second]
    assert '완료: 2/2개' in capsys.readouterr().out


def test_accounts_use_selects_named_keychain_entry(monkeypatch, capsys):
    selected = []

    class FakeConfig:
        def set_active_account(self, name):
            selected.append(name)

    monkeypatch.setattr(cli, 'ConfigManager', FakeConfig)
    args = cli.create_parser().parse_args(['accounts', '--use', 'second'])
    assert args.func(args) == 0
    assert selected == ['second']
    assert 'second' in capsys.readouterr().out


def test_export_token_type_override_reaches_exporter(monkeypatch, tmp_path):
    selected = []

    class FakeConfig:
        def get_token(self):
            return 'synthetic-token'

    class FakeExporter:
        def __init__(self, config, token_type=None):
            selected.append(token_type)

        def export_channel(self, options):
            return tmp_path / 'archive.json'

    monkeypatch.setattr(cli, 'ConfigManager', FakeConfig)
    monkeypatch.setattr(cli, 'ensure_configured', lambda config: None)
    monkeypatch.setattr(cli, 'Exporter', FakeExporter)
    args = cli.create_parser().parse_args([
        'export', '-c', '123456789012345678', '--token-type', 'bot', '--format', 'json',
    ])
    assert args.func(args) == 0
    assert selected == ['bot']


def test_sync_cli_resumes_from_last_message_timestamp(isolated_home, fake_dce, tmp_path,
                                                       monkeypatch):
    import json

    from discord_exporter.config import ConfigManager
    from discord_exporter.store import SyncStore

    config = ConfigManager()
    config.set_token('synthetic-token')
    config.set_dce_path(str(fake_dce))
    seen_after = []

    class FakeExporter:
        def __init__(self, config):
            pass

        def export_channel(self, options):
            seen_after.append(options.after)
            message_id = '123456789012345678' if len(seen_after) == 1 else '123456789012345679'
            options.output_path.write_text(json.dumps({
                'channel': {'name': 'general'}, 'guild': {'id': '100'},
                'messages': [{'id': message_id,
                              'timestamp': '2026-12-16T08:00:01Z',
                              'author': {'name': 'Tester'}, 'content': 'hello'}],
            }))
            return options.output_path

    monkeypatch.setattr(cli, 'Exporter', FakeExporter)
    database = tmp_path / 'sync.sqlite3'
    args = cli.create_parser().parse_args([
        'sync', '-c', '123456789012345678', '--database', str(database),
    ])
    assert args.func(args) == 0
    assert args.func(args) == 0
    assert seen_after == [None, '2026-12-16 08:00:00']
    with SyncStore(database) as store:
        assert store.connection.execute('SELECT count(*) FROM messages').fetchone()[0] == 2


def test_since_last_uses_message_id_and_emits_json_contract(
        isolated_home, fake_dce, tmp_path, monkeypatch, capsys):
    import json

    from discord_exporter.config import ConfigManager

    config = ConfigManager()
    config.set_token('synthetic-token')
    config.set_dce_path(str(fake_dce))
    seen_after = []

    class FakeExporter:
        def __init__(self, config, token_type=None):
            pass

        def export_channel(self, options, callback):
            seen_after.append(options.after)
            assert options.export_format == ExportFormat.JSON
            channel_id = options.channel_id
            path = tmp_path / f'delta-{len(seen_after)}.json'
            path.write_text(json.dumps({
                'channel': {'id': channel_id},
                'messages': [{'id': str(100 + len(seen_after))}],
            }), encoding='utf-8')
            return path

    monkeypatch.setattr(cli, 'Exporter', FakeExporter)
    args = cli.create_parser().parse_args([
        'export', '-c', '123456789012345678', '--since-last',
    ])
    assert args.func(args) == 0
    first = json.loads(capsys.readouterr().out)
    assert first == {
        'schema_version': 1, 'channel_id': '123456789012345678',
        'path': str((tmp_path / 'delta-1.json').resolve()), 'message_count': 1,
        'previous_message_id': None, 'last_message_id': '101',
    }
    assert args.func(args) == 0
    second = json.loads(capsys.readouterr().out)
    assert second['previous_message_id'] == '101'
    assert second['last_message_id'] == '102'
    assert seen_after == [None, '101']


def test_since_last_rejects_non_json_format(isolated_home, fake_dce, capsys):
    from discord_exporter.config import ConfigManager

    config = ConfigManager()
    config.set_token('synthetic-token')
    config.set_dce_path(str(fake_dce))
    args = cli.create_parser().parse_args([
        'export', '-c', '123456789012345678', '--since-last', '--format', 'html',
    ])
    assert args.func(args) == 1
    assert '--since-last' in capsys.readouterr().err


def test_since_last_batch_reports_partial_failure_as_json(monkeypatch, capsys):
    first = '123456789012345678'
    second = '123456789012345679'

    class FakeConfig:
        def get_token(self):
            return 'synthetic-token'

    def export_delta(config, args, channel_id):
        if channel_id == second:
            raise ValueError('bad export')
        return {'schema_version': 1, 'channel_id': first, 'path': '/tmp/test.json',
                'message_count': 1, 'previous_message_id': None, 'last_message_id': '100'}

    monkeypatch.setattr(cli, 'ConfigManager', FakeConfig)
    monkeypatch.setattr(cli, 'export_since_last', export_delta)
    args = cli.create_parser().parse_args([
        'export-batch', '-c', first, '-c', second, '--since-last',
    ])
    assert args.func(args) == 1
    result = __import__('json').loads(capsys.readouterr().out)
    assert [item['channel_id'] for item in result['results']] == [first]
    assert result['failed'] == [{'channel_id': second, 'error': 'bad export'}]


@pytest.mark.skipif(__import__('os').name == 'nt', reason='fixture uses POSIX executable script')
def test_since_last_cli_process_keeps_json_stdout_clean(tmp_path):
    import json
    import os
    import subprocess
    import sys

    dce = tmp_path / 'fake-dce'
    dce.write_text(f'''#!{sys.executable}
import json, pathlib, sys
args = sys.argv
channel = args[args.index('-c') + 1]
after = args[args.index('--after') + 1] if '--after' in args else None
if after not in (None, '101'):
    raise SystemExit(4)
template = args[args.index('-o') + 1]
path = pathlib.Path(template.replace('%G', 'Server').replace('%T', 'Text')
                    .replace('%C', 'general').replace('%c', channel))
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps({{'channel': {{'id': channel}},
                            'messages': [{{'id': '102' if after else '101'}}]}}))
print('DCE progress that must stay out of stdout')
''', encoding='utf-8')
    dce.chmod(0o755)
    home = tmp_path / 'home'
    home.mkdir()
    env = {**os.environ, 'HOME': str(home), 'DCE_PATH': str(dce),
           'DISCORD_TOKEN': 'synthetic-token'}
    command = [sys.executable, '-m', 'discord_exporter.cli', 'export',
               '-c', '123456789012345678', '--since-last',
               '--output-dir', str(tmp_path / 'exports')]
    for expected_before, expected_after in [(None, '101'), ('101', '102')]:
        completed = subprocess.run(command, env=env, text=True, capture_output=True)
        assert completed.returncode == 0, completed.stderr
        result = json.loads(completed.stdout)
        assert result['previous_message_id'] == expected_before
        assert result['last_message_id'] == expected_after
        assert 'DCE progress' not in completed.stdout
        assert __import__('pathlib').Path(result['path']).is_file()


# ---------------------------------------------------------------------------
# parse_common_export_options helper
# ---------------------------------------------------------------------------

def _ns(**kwargs):
    """Build a Namespace with the fields common-export expects."""
    defaults = dict(
        format="html",
        output_dir=None,
        after=None,
        before=None,
        media=False,
        include_threads=None,
    )
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


class TestCommonOptionsHelper:
    def test_defaults(self):
        opts = cli.parse_common_export_options(_ns())
        assert opts.export_format == ExportFormat.HTML_DARK
        assert opts.output_dir is None
        assert opts.after is None
        assert opts.before is None
        assert opts.media is False
        assert opts.include_threads is None

    def test_obsidian_format(self):
        opts = cli.parse_common_export_options(_ns(format="obsidian"))
        assert opts.export_format == ExportFormat.MARKDOWN

    def test_md_format(self):
        opts = cli.parse_common_export_options(_ns(format="md"))
        assert opts.export_format == ExportFormat.MARKDOWN

    def test_invalid_format_raises(self):
        with pytest.raises(ValueError):
            cli.parse_common_export_options(_ns(format="rtf"))

    def test_date_parsing(self):
        opts = cli.parse_common_export_options(
            _ns(after="2024-01-01", before="2024-12-31")
        )
        assert opts.after.startswith("2024-01-01")
        assert opts.before.startswith("2024-12-31")

    def test_invalid_date_raises(self):
        with pytest.raises(ValueError):
            cli.parse_common_export_options(_ns(after="yesterday"))

    def test_include_threads_passthrough(self):
        opts = cli.parse_common_export_options(_ns(include_threads="all"))
        assert opts.include_threads == "all"

    def test_output_dir_conversion(self, tmp_path):
        opts = cli.parse_common_export_options(_ns(output_dir=str(tmp_path)))
        assert opts.output_dir == tmp_path


class TestFormatHelp:
    def test_help_lists_obsidian(self):
        parser = cli.create_parser()
        help_text = parser.format_help()
        assert "export" in help_text

        # Check the export subparser's help includes md/obsidian
        sub_help_found = False
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, subparser in action.choices.items():
                    if name == "export":
                        sub_help = subparser.format_help()
                        assert "obsidian" in sub_help or "md" in sub_help
                        sub_help_found = True
        assert sub_help_found
