"""SQLite sync state advances only after valid JSON and keeps FTS in sync."""

import json
import os
import stat

import pytest

from discord_exporter.store import SyncStore, after_timestamp


def _write_export(path, messages):
    path.write_text(json.dumps({
        'guild': {'id': '100', 'name': 'Server'},
        'channel': {'id': '200', 'name': 'general'},
        'messages': messages,
    }), encoding='utf-8')


def test_ingest_deduplicates_and_updates_fts_and_cursor(tmp_path):
    export = tmp_path / 'channel.json'
    first = {'id': '123456789012345678', 'timestamp': '2026-12-16T08:00:00Z',
             'author': {'name': 'Tester'}, 'content': 'hello archive'}
    _write_export(export, [first])
    with SyncStore(tmp_path / 'sync.sqlite3') as store:
        assert store.ingest_export('default', '200', export) == 1
        assert store.get_state('default', '200').last_message_id == first['id']
        assert len(store.search('archive')) == 1

        updated = {**first, 'content': 'updated content'}
        second = {'id': '123456789012345679', 'timestamp': '2026-12-16T08:00:01Z',
                  'author': {'name': 'Tester'}, 'content': 'new message'}
        _write_export(export, [updated, second])
        store.ingest_export('default', '200', export)
        assert len(store.search('archive')) == 0
        assert len(store.search('updated')) == 1
        assert len(store.search('message')) == 1
        assert store.connection.execute('SELECT count(*) FROM messages').fetchone()[0] == 2
        assert store.get_state('default', '200').last_message_id == second['id']
        assert store.get_state('other', '200').last_message_id is None


def test_invalid_export_does_not_advance_cursor(tmp_path):
    export = tmp_path / 'broken.json'
    export.write_text('{"messages": [{"id": "bad"}]}')
    with SyncStore(tmp_path / 'sync.sqlite3') as store:
        with pytest.raises(ValueError):
            store.ingest_export('default', '200', export)
        assert store.get_state('default', '200').last_timestamp is None


def test_after_timestamp_overlaps_one_second():
    assert after_timestamp('2026-12-16T08:00:01Z') == '2026-12-16 08:00:00'
    assert after_timestamp(None) is None


@pytest.mark.skipif(os.name == 'nt', reason='Windows uses profile ACLs')
def test_database_is_owner_only(tmp_path):
    path = tmp_path / 'sync.sqlite3'
    with SyncStore(path):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
