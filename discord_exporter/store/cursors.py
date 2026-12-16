"""Per-channel cursors for JSON file exports."""

import json
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class ExportCursorResult:
    message_count: int
    last_message_id: Optional[str]


class ExportCursorStore:
    """Advance a channel only after its DCE JSON file is valid and saved."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != 'nt':
            descriptor = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
            os.close(descriptor)
            self.path.chmod(0o600)
        self.connection = sqlite3.connect(self.path)
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS export_cursors (
                account TEXT NOT NULL,
                token_type TEXT NOT NULL,
                channel_id TEXT NOT NULL,
                last_message_id TEXT NOT NULL,
                PRIMARY KEY(account, token_type, channel_id)
            )
        ''')

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.connection.close()

    def get(self, account: str, token_type: str, channel_id: str) -> Optional[str]:
        row = self.connection.execute(
            'SELECT last_message_id FROM export_cursors '
            'WHERE account=? AND token_type=? AND channel_id=?',
            (account, token_type, channel_id),
        ).fetchone()
        return row[0] if row else None

    def advance_from_json(self, account: str, token_type: str,
                          channel_id: str, path: Path) -> ExportCursorResult:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not isinstance(data.get('messages'), list):
            raise ValueError('DCE JSON에 messages 목록이 없습니다.')
        exported_channel = (data.get('channel') or {}).get('id')
        if exported_channel is not None and str(exported_channel) != channel_id:
            raise ValueError('DCE JSON의 채널 ID가 요청한 채널과 다릅니다.')
        ids = []
        for message in data['messages']:
            if not isinstance(message, dict) or not str(message.get('id', '')).isdigit():
                raise ValueError('DCE JSON의 메시지 ID가 올바르지 않습니다.')
            ids.append(int(message['id']))
        current = self.get(account, token_type, channel_id)
        latest = max(ids, default=int(current) if current else None)
        if latest is None or (current and latest <= int(current)):
            return ExportCursorResult(len(ids), current)
        with self.connection:
            self.connection.execute(
                'INSERT INTO export_cursors(account, token_type, channel_id, last_message_id) '
                'VALUES (?, ?, ?, ?) ON CONFLICT(account, token_type, channel_id) '
                'DO UPDATE SET last_message_id=excluded.last_message_id',
                (account, token_type, channel_id, str(latest)),
            )
        return ExportCursorResult(len(ids), str(latest))
