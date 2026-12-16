"""Message-ID cursors advance only after a valid JSON export."""

import json
import os
import stat

import pytest

from discord_exporter.store import ExportCursorStore


def write_export(path, channel_id, ids):
    path.write_text(json.dumps({
        'channel': {'id': channel_id, 'name': 'general'},
        'messages': [{'id': message_id, 'content': 'test'} for message_id in ids],
    }), encoding='utf-8')


def test_cursor_uses_highest_message_id_and_is_account_scoped(tmp_path):
    path = tmp_path / 'delta.json'
    write_export(path, '200', ['100', '103', '102'])
    with ExportCursorStore(tmp_path / 'cursors.sqlite3') as store:
        result = store.advance_from_json('first', 'bot', '200', path)
        assert result.message_count == 3
        assert result.last_message_id == '103'
        assert store.get('first', 'bot', '200') == '103'
        assert store.get('first', 'user', '200') is None
        assert store.get('second', 'bot', '200') is None
        write_export(path, '200', [])
        assert store.advance_from_json('first', 'bot', '200', path).last_message_id == '103'


def test_bad_json_or_wrong_channel_does_not_advance(tmp_path):
    path = tmp_path / 'delta.json'
    database = tmp_path / 'cursors.sqlite3'
    with ExportCursorStore(database) as store:
        path.write_text('{"messages": [{"id": "bad"}]}', encoding='utf-8')
        with pytest.raises(ValueError):
            store.advance_from_json('first', 'user', '200', path)
        write_export(path, 'other', ['100'])
        with pytest.raises(ValueError):
            store.advance_from_json('first', 'user', '200', path)
        assert store.get('first', 'user', '200') is None


@pytest.mark.skipif(os.name == 'nt', reason='Windows uses profile ACLs')
def test_cursor_database_is_owner_only(tmp_path):
    database = tmp_path / 'cursors.sqlite3'
    with ExportCursorStore(database):
        assert stat.S_IMODE(database.stat().st_mode) == 0o600
