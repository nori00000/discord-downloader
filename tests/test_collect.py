"""Discord collection emits unique signal-hub envelopes and durable cursors."""

import json
import os
import stat
import sys
from datetime import datetime, timezone

import pytest

from discord_exporter import cli, dce_install
from discord_exporter import collect as collector
from discord_exporter.config import ConfigManager
from discord_exporter.dce_install import DCE_VERSION, install_latest, is_verified_install

CHANNEL_ID = '123456789012345678'
GUILD_ID = '223456789012345678'
AUTHOR_ID = '323456789012345678'


def _raw(path, messages):
    path.write_text(json.dumps({
        'guild': {'id': GUILD_ID, 'name': 'Test server'},
        'channel': {'id': CHANNEL_ID, 'name': 'general'},
        'messages': messages,
    }), encoding='utf-8')


def _message(message_id='423456789012345678', text='합성 메시지'):
    return {
        'id': message_id, 'timestamp': '2026-12-16T08:00:00Z',
        'content': text, 'author': {'id': AUTHOR_ID, 'name': 'Synthetic'},
        'attachments': [],
    }


def test_load_settings_uses_nonsecret_targets_and_relative_paths(tmp_path):
    path = tmp_path / 'collect.json'
    path.write_text(json.dumps({'account': 'archivebot', 'token_type': 'bot',
                                'channels': [{'guild_id': GUILD_ID,
                                              'channel_id': CHANNEL_ID}]}))
    settings = collector.load_settings(path)
    assert settings.targets == (collector.CollectTarget(GUILD_ID, CHANNEL_ID),)
    assert settings.output_dir == tmp_path / 'out'
    assert settings.database == tmp_path / 'data/collect.sqlite3'
    assert 'token' not in json.loads(path.read_text())


def test_load_settings_rejects_plaintext_token(tmp_path):
    path = tmp_path / 'collect.json'
    path.write_text(json.dumps({'channels': [{'channel_id': CHANNEL_ID}],
                                'token': 'synthetic-token'}))
    with pytest.raises(ValueError, match='키체인'):
        collector.load_settings(path)


def test_collector_deduplicates_and_matches_signal_hub_envelope(tmp_path):
    raw = tmp_path / 'raw.json'
    _raw(raw, [_message()])
    target = collector.CollectTarget(GUILD_ID, CHANNEL_ID)
    collected_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    database = tmp_path / 'data/collect.sqlite3'
    with collector.CollectorStore(database) as store:
        assert store.ingest('archivebot', 'bot', target, raw, collected_at) == 1
        assert store.cursor('archivebot', 'bot', CHANNEL_ID) == '423456789012345678'
        assert store.ingest('archivebot', 'bot', target, raw, collected_at) == 0
        paths = store.materialize(tmp_path / 'out')
        assert len(paths) == 1
        lines = paths[0].read_text(encoding='utf-8').splitlines()
        assert len(lines) == 1
        item = json.loads(lines[0])
        assert tuple(item) == collector.ENVELOPE_FIELDS
        assert item['item_uid'] == f'discord:{CHANNEL_ID}:423456789012345678'
        assert item['channel_type'] == 'messenger'
        assert item['platform'] == 'discord'
        assert item['container'] == f'discord:{GUILD_ID}:{CHANNEL_ID}'
        assert item['author_ref'].startswith('discord:sha256:')
        assert AUTHOR_ID not in lines[0]
        assert item['url'].endswith(f'/{CHANNEL_ID}/423456789012345678')
        assert item['published_at'] == '2026-12-16T08:00:00+00:00'
        assert item['collected_at'] == collected_at
        assert item['text'] == '합성 메시지'
        assert item['raw_ref'].startswith(raw.resolve().as_uri())
        assert item['hints'] == [] and isinstance(item['meta'], dict)
        assert item['meta']['raw_offset'] == 0


def test_invalid_message_keeps_cursor_and_jsonl_unchanged(tmp_path):
    raw = tmp_path / 'raw.json'
    _raw(raw, [_message(), {'id': 'bad', 'timestamp': '2026-12-16T08:00:01Z'}])
    target = collector.CollectTarget(GUILD_ID, CHANNEL_ID)
    with collector.CollectorStore(tmp_path / 'state.sqlite3') as store:
        with pytest.raises(ValueError):
            store.ingest('default', 'user', target, raw, '2026-12-16T09:00:00+00:00')
        assert store.cursor('default', 'user', CHANNEL_ID) is None
        assert store.materialize(tmp_path / 'out') == []


def test_jsonl_appends_without_changing_consumed_prefix(tmp_path):
    raw = tmp_path / 'raw.json'
    first = _message()
    second = _message('423456789012345679', '두 번째 합성 메시지')
    target = collector.CollectTarget(GUILD_ID, CHANNEL_ID)
    with collector.CollectorStore(tmp_path / 'state.sqlite3') as store:
        _raw(raw, [first])
        store.ingest('default', 'bot', target, raw, '2026-12-16T09:00:00+00:00')
        destination = store.materialize(tmp_path / 'out')[0]
        prefix = destination.read_bytes()
        offset = len(prefix)
        _raw(raw, [first, second])
        store.ingest('default', 'bot', target, raw, '2026-12-16T09:00:00+00:00')
        store.materialize(tmp_path / 'out')
        assert destination.read_bytes().startswith(prefix)
        with destination.open('rb') as stream:
            stream.seek(offset)
            new_lines = stream.read().splitlines()
        assert len(new_lines) == 1
        assert json.loads(new_lines[0])['meta']['message_id'] == second['id']
        store.materialize(tmp_path / 'out')
        assert len(destination.read_bytes().splitlines()) == 2


def test_collect_two_runs_second_adds_zero_duplicates(
        isolated_home, fake_dce, tmp_path, monkeypatch):
    config = ConfigManager()
    config.set_token('synthetic-token')
    config.set_dce_path(str(fake_dce))
    settings = collector.CollectSettings(
        None, None, (collector.CollectTarget(GUILD_ID, CHANNEL_ID),),
        tmp_path / 'out', tmp_path / 'raw', tmp_path / 'data/collect.sqlite3',
    )
    seen_after = []

    class FakeExporter:
        def __init__(self, config, token_type=None):
            pass

        def export_channel(self, options, callback):
            seen_after.append(options.after)
            assert options.utc and options.export_format.value == 'Json'
            _raw(options.output_path, [_message()])
            return options.output_path

    monkeypatch.setattr(collector, 'Exporter', FakeExporter)
    first = collector.collect(settings, config)
    second = collector.collect(settings, config)
    assert first['new_items'] == 1
    assert second['new_items'] == 0
    assert seen_after == [None, '423456789012345678']
    lines = next(settings.output_dir.glob('discord-*.jsonl')).read_text().splitlines()
    assert len(lines) == 1
    assert len(list(settings.raw_dir.rglob('*.json'))) == 1


def test_collect_cli_summary_uses_configured_targets(tmp_path, monkeypatch, capsys):
    settings_path = tmp_path / 'collect.json'
    settings_path.write_text(json.dumps({'channels': [{'channel_id': CHANNEL_ID}]}))
    seen = []

    def fake_collect(settings, unattended=False):
        seen.append(settings.targets[0].channel_id)
        return {'new_items': 2, 'completed': {CHANNEL_ID: 2},
                'failed': {}, 'paths': [tmp_path / 'out/discord-2026-12-16.jsonl']}

    monkeypatch.setattr(cli, 'collect', fake_collect)
    args = cli.create_parser().parse_args(
        ['collect', '--since-last', '--config', str(settings_path)])
    assert args.since_last
    assert args.func(args) == 0
    summary = json.loads(capsys.readouterr().out)
    assert seen == [CHANNEL_ID]
    assert summary['new_items'] == 2
    assert summary['completed_channels'] == 1


def test_unattended_rejects_missing_dce_without_download(
        isolated_home, tmp_path, monkeypatch):
    config = ConfigManager()
    config.set_token('synthetic-token')
    settings = collector.CollectSettings(
        None, None, (collector.CollectTarget(GUILD_ID, CHANNEL_ID),),
        tmp_path / 'out', tmp_path / 'raw', tmp_path / 'state.sqlite3',
    )
    monkeypatch.setattr(collector, 'install_latest',
                        lambda config: pytest.fail('unattended downloaded DCE'))
    with pytest.raises(RuntimeError, match='사전 설치'):
        collector.collect(settings, config, unattended=True)
    assert not settings.output_dir.exists()


def test_managed_dce_digest_detects_change(isolated_home, monkeypatch):
    monkeypatch.setattr(dce_install, 'asset_name',
                        lambda: 'DiscordChatExporter.Cli.osx-arm64.zip')
    config = ConfigManager()
    dce = (config.get_config_path() / 'dce' / DCE_VERSION /
           'DiscordChatExporter.Cli.osx-arm64' /
           ('DiscordChatExporter.Cli.exe' if os.name == 'nt' else 'DiscordChatExporter.Cli'))
    dce.parent.mkdir(parents=True)
    dce.write_text('synthetic executable')
    config.set_dce_path(str(dce))
    # In a real installation this digest is recorded after archive SHA-256 verification.
    install_latest(config)
    assert is_verified_install(config)
    dce.write_text('changed executable')
    assert not is_verified_install(config)


@pytest.mark.skipif(os.name == 'nt', reason='test uses a POSIX executable shebang')
def test_real_exporter_argv_and_failed_run_preserves_cursor(
        isolated_home, tmp_path):
    config = ConfigManager()
    config.set_token('synthetic-token')
    script = tmp_path / 'fake-dce'
    argv_path = tmp_path / 'argv.json'
    script.write_text(
        f'#!{sys.executable}\n'
        'import json, os, pathlib, sys\n'
        f'pathlib.Path({str(argv_path)!r}).write_text(json.dumps(sys.argv[1:]))\n'
        'if os.environ.get("DISCORD_TOKEN") != "synthetic-token": sys.exit(7)\n'
        'if os.environ.get("FAKE_DCE_FAIL") == "1": sys.exit(9)\n'
        f'data = {{"guild": {{"id": "{GUILD_ID}"}}, '
        f'"channel": {{"id": "{CHANNEL_ID}"}}, '
        f'"messages": [{json.dumps(_message())}]}}\n'
        'pathlib.Path(sys.argv[sys.argv.index("-o") + 1]).write_text(json.dumps(data))\n',
    )
    script.chmod(0o755)
    config.set_dce_path(str(script))
    settings = collector.CollectSettings(
        None, None, (collector.CollectTarget(GUILD_ID, CHANNEL_ID),),
        tmp_path / 'out', tmp_path / 'raw', tmp_path / 'state.sqlite3',
    )
    first = collector.collect(settings, config)
    assert first['new_items'] == 1
    args = json.loads(argv_path.read_text())
    assert '--utc' in args and '--after' not in args
    assert 'synthetic-token' not in args and '-t' not in args
    os.environ['FAKE_DCE_FAIL'] = '1'
    try:
        failed = collector.collect(settings, config)
    finally:
        os.environ.pop('FAKE_DCE_FAIL')
    assert failed['failed'] and failed['new_items'] == 0
    args = json.loads(argv_path.read_text())
    assert args[args.index('--after') + 1] == _message()['id']
    assert '--utc' in args and 'synthetic-token' not in args
    with collector.CollectorStore(settings.database) as store:
        assert store.cursor('default', 'user', CHANNEL_ID) == _message()['id']


@pytest.mark.skipif(os.name == 'nt', reason='Windows uses profile ACLs')
def test_collection_files_are_owner_only(tmp_path):
    raw = tmp_path / 'raw.json'
    _raw(raw, [_message()])
    database = tmp_path / 'data/collect.sqlite3'
    with collector.CollectorStore(database) as store:
        store.ingest('default', 'bot', collector.CollectTarget(GUILD_ID, CHANNEL_ID),
                     raw, '2026-12-16T09:00:00+00:00')
        output = store.materialize(tmp_path / 'out')[0]
    assert stat.S_IMODE(database.stat().st_mode) == 0o600
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
