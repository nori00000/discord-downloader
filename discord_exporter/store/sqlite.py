"""SQLite message, FTS5 and per-account sync state storage."""

import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class SyncState:
    last_message_id: Optional[str]
    last_timestamp: Optional[str]


def after_timestamp(last_timestamp: Optional[str]) -> Optional[str]:
    """Overlap one second because DCE filters by date, then deduplicate by ID."""
    if not last_timestamp:
        return None
    parsed = datetime.fromisoformat(last_timestamp.replace('Z', '+00:00'))
    return (parsed - timedelta(seconds=1)).strftime('%Y-%m-%d %H:%M:%S')


class SyncStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != 'nt':
            try:
                descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                self.path.chmod(0o600)
            else:
                os.close(descriptor)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS channels (
                id TEXT PRIMARY KEY, guild_id TEXT, name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY, channel_id TEXT NOT NULL,
                timestamp TEXT NOT NULL, author TEXT NOT NULL, content TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
                content, content='messages', content_rowid='rowid'
            );
            CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
                INSERT INTO messages_fts(rowid, content) VALUES (new.rowid, new.content);
            END;
            CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
                INSERT INTO messages_fts(messages_fts, rowid, content)
                VALUES ('delete', old.rowid, old.content);
            END;
            CREATE TRIGGER IF NOT EXISTS messages_au AFTER UPDATE ON messages BEGIN
                INSERT INTO messages_fts(messages_fts, rowid, content)
                VALUES ('delete', old.rowid, old.content);
                INSERT INTO messages_fts(rowid, content) VALUES (new.rowid, new.content);
            END;
            CREATE TABLE IF NOT EXISTS sync_state (
                account TEXT NOT NULL, channel_id TEXT NOT NULL,
                last_message_id TEXT, last_timestamp TEXT,
                last_synced_at TEXT NOT NULL,
                PRIMARY KEY(account, channel_id)
            );
        """)

    def close(self) -> None:
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    def get_state(self, account: str, channel_id: str) -> SyncState:
        row = self.connection.execute(
            'SELECT last_message_id, last_timestamp FROM sync_state WHERE account=? AND channel_id=?',
            (account, channel_id),
        ).fetchone()
        return SyncState(row['last_message_id'], row['last_timestamp']) if row else SyncState(None, None)

    def ingest_export(self, account: str, channel_id: str, json_path: Path) -> int:
        """Upsert an export and advance its cursor only after a full valid parse."""
        data = json.loads(Path(json_path).read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not isinstance(data.get('messages'), list):
            raise ValueError('DCE JSON에 messages 목록이 없습니다.')
        channel = data.get('channel') or {}
        guild = data.get('guild') or {}
        messages = []
        for message in data['messages']:
            message_id = str(message.get('id', ''))
            timestamp = str(message.get('timestamp', ''))
            if not message_id.isdigit() or not timestamp:
                raise ValueError('DCE JSON 메시지 ID 또는 시각이 올바르지 않습니다.')
            author = message.get('author') or {}
            messages.append((message_id, channel_id, timestamp,
                             str(author.get('nickname') or author.get('name') or ''),
                             str(message.get('content') or '')))

        previous = self.get_state(account, channel_id)
        latest_id = previous.last_message_id
        latest_timestamp = previous.last_timestamp
        for message_id, _, timestamp, _, _ in messages:
            if latest_id is None or int(message_id) > int(latest_id):
                latest_id, latest_timestamp = message_id, timestamp

        with self.connection:
            self.connection.execute(
                'INSERT INTO channels(id, guild_id, name) VALUES (?, ?, ?) '
                'ON CONFLICT(id) DO UPDATE SET guild_id=excluded.guild_id, name=excluded.name',
                (channel_id, str(guild.get('id') or ''), str(channel.get('name') or channel_id)),
            )
            self.connection.executemany(
                'INSERT INTO messages(id, channel_id, timestamp, author, content) '
                'VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET '
                'channel_id=excluded.channel_id, timestamp=excluded.timestamp, '
                'author=excluded.author, content=excluded.content',
                messages,
            )
            self.connection.execute(
                'INSERT INTO sync_state(account, channel_id, last_message_id, last_timestamp, last_synced_at) '
                'VALUES (?, ?, ?, ?, ?) ON CONFLICT(account, channel_id) DO UPDATE SET '
                'last_message_id=excluded.last_message_id, last_timestamp=excluded.last_timestamp, '
                'last_synced_at=excluded.last_synced_at',
                (account, channel_id, latest_id, latest_timestamp,
                 datetime.now().astimezone().isoformat()),
            )
        return len(messages)

    def search(self, query: str, limit: int = 20) -> list[sqlite3.Row]:
        return self.connection.execute(
            'SELECT m.id, m.channel_id, m.timestamp, m.author, m.content '
            'FROM messages_fts JOIN messages m ON m.rowid=messages_fts.rowid '
            'WHERE messages_fts MATCH ? ORDER BY m.timestamp DESC LIMIT ?',
            (query, limit),
        ).fetchall()
