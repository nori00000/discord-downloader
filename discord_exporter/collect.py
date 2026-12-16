"""Incremental Discord collection into signal-hub envelope JSONL."""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from uuid import uuid4

from .config import ConfigManager
from .core.errors import ErrorCode
from .dce_install import install_latest, is_verified_install
from .exporter import Exporter, ExportOptions
from .utils import ExportFormat, sanitize_error_message, validate_channel_id, validate_guild_id

ENVELOPE_FIELDS = (
    'item_uid', 'channel_type', 'platform', 'container', 'author_ref', 'url',
    'published_at', 'collected_at', 'text', 'raw_ref', 'hints', 'meta',
)


@dataclass(frozen=True)
class CollectTarget:
    guild_id: Optional[str]
    channel_id: str


@dataclass(frozen=True)
class CollectSettings:
    account: Optional[str]
    token_type: Optional[str]
    targets: tuple[CollectTarget, ...]
    output_dir: Path
    raw_dir: Path
    database: Path


def load_settings(path: Path) -> CollectSettings:
    """Read nonsecret targets and paths relative to the settings file."""
    path = Path(path).expanduser().resolve()
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not isinstance(data.get('channels'), list):
        raise ValueError('collect 설정에는 channels 목록이 필요합니다.')
    if any(key in data for key in ('token', 'password', 'secret')):
        raise ValueError('collect 설정에 비밀 토큰을 넣지 마세요. 키체인을 사용하세요.')
    targets = []
    seen = set()
    for entry in data['channels']:
        if not isinstance(entry, dict):
            raise ValueError('channels 항목은 객체여야 합니다.')
        channel_id = validate_channel_id(str(entry.get('channel_id', '')))
        guild = entry.get('guild_id')
        guild_id = validate_guild_id(str(guild)) if guild is not None else None
        if channel_id in seen:
            raise ValueError(f'중복 채널 ID: {channel_id}')
        seen.add(channel_id)
        targets.append(CollectTarget(guild_id, channel_id))
    if not targets:
        raise ValueError('collect 설정에 채널을 하나 이상 지정하세요.')
    account = data.get('account')
    if account is not None:
        account = ConfigManager._validate_account(account)
    token_type = data.get('token_type')
    if token_type not in (None, 'user', 'bot'):
        raise ValueError('token_type은 user 또는 bot이어야 합니다.')

    def location(key: str, default: str) -> Path:
        value = data.get(key, default)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'{key}는 경로 문자열이어야 합니다.')
        candidate = Path(value).expanduser()
        return (candidate if candidate.is_absolute() else path.parent / candidate).resolve()

    return CollectSettings(
        account, token_type, tuple(targets),
        location('output_dir', 'out'), location('raw_dir', 'raw'),
        location('database', 'data/collect.sqlite3'),
    )


def _utc_timestamp(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def _envelope(message: dict, index: int, target: CollectTarget,
              raw_path: Path, salt: bytes, collected_at: str, room_name: str) -> dict:
    message_id = str(message.get('id', ''))
    if not message_id.isdigit():
        raise ValueError('DCE JSON의 메시지 ID가 올바르지 않습니다.')
    timestamp = message.get('timestamp')
    if not isinstance(timestamp, str) or not timestamp:
        raise ValueError('DCE JSON의 메시지 시각이 없습니다.')
    published_at = _utc_timestamp(timestamp)
    author = message.get('author') or {}
    author_id = str(author.get('id') or '')
    author_ref = ('discord:sha256:' + hmac.new(salt, author_id.encode(), hashlib.sha256).hexdigest()
                  if author_id else None)
    content = message.get('content')
    text = str(content).strip() if content is not None else ''
    attachments = message.get('attachments') or []
    if not text:
        text = f'[첨부 파일 {len(attachments)}개]' if attachments else '[내용 없음]'
    guild_id = target.guild_id or '@me'
    item_uid = f'discord:{target.channel_id}:{message_id}'
    reference = message.get('reference') or {}
    reply_id = reference.get('messageId')
    envelope = {
        'item_uid': item_uid,
        'channel_type': 'messenger',
        'platform': 'discord',
        'container': f'discord:{guild_id}:{target.channel_id}',
        'author_ref': author_ref,
        'url': f'https://discord.com/channels/{guild_id}/{target.channel_id}/{message_id}',
        'published_at': published_at,
        'collected_at': collected_at,
        'text': text,
        'raw_ref': f'{raw_path.resolve().as_uri()}#/messages/{index}',
        'hints': [],
        'meta': {
            'guild_id': target.guild_id,
            'channel_id': target.channel_id,
            'message_id': message_id,
            'room_name': room_name,
            'attachment_count': len(attachments),
            'reply_to_item_uid': f'discord:{target.channel_id}:{reply_id}' if reply_id else None,
            'raw_offset': index,
        },
    }
    json.dumps(envelope, ensure_ascii=False).encode('utf-8')
    return envelope


class CollectorStore:
    """Keep unique envelopes, channel cursors and the local author hash salt."""

    def __init__(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != 'nt':
            path.parent.chmod(0o700)
            fd = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
            os.close(fd)
            path.chmod(0o600)
        self.connection = sqlite3.connect(path)
        self.connection.execute('PRAGMA busy_timeout=5000')
        self.connection.executescript('''
            CREATE TABLE IF NOT EXISTS collector_meta (
                key TEXT PRIMARY KEY, value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS collected_items (
                item_uid TEXT PRIMARY KEY, collected_date TEXT NOT NULL,
                envelope_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS collect_cursors (
                account TEXT NOT NULL, token_type TEXT NOT NULL,
                channel_id TEXT NOT NULL, last_message_id TEXT NOT NULL,
                PRIMARY KEY(account, token_type, channel_id)
            );
        ''')
        row = self.connection.execute(
            "SELECT value FROM collector_meta WHERE key='author_salt'"
        ).fetchone()
        if row is None:
            with self.connection:
                self.connection.execute(
                    "INSERT OR IGNORE INTO collector_meta(key,value) VALUES('author_salt',?)",
                    (secrets.token_hex(32),),
                )
            row = self.connection.execute(
                "SELECT value FROM collector_meta WHERE key='author_salt'"
            ).fetchone()
        self.author_salt = bytes.fromhex(row[0])

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.connection.close()

    def cursor(self, account: str, token_type: str, channel_id: str) -> Optional[str]:
        row = self.connection.execute(
            'SELECT last_message_id FROM collect_cursors '
            'WHERE account=? AND token_type=? AND channel_id=?',
            (account, token_type, channel_id),
        ).fetchone()
        return row[0] if row else None

    def ingest(self, account: str, token_type: str, target: CollectTarget,
               raw_path: Path, collected_at: str) -> int:
        """Validate the full DCE file before writing envelopes or cursor."""
        data = json.loads(raw_path.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not isinstance(data.get('messages'), list):
            raise ValueError('DCE JSON에 messages 목록이 없습니다.')
        channel = data.get('channel') or {}
        if str(channel.get('id', '')) != target.channel_id:
            raise ValueError('DCE JSON의 채널 ID가 설정과 다릅니다.')
        guild = data.get('guild') or {}
        if target.guild_id and str(guild.get('id', '')) != target.guild_id:
            raise ValueError('DCE JSON의 서버 ID가 설정과 다릅니다.')
        room_name = str(channel.get('name') or target.channel_id)
        envelopes = [_envelope(message, index, target, raw_path, self.author_salt,
                               collected_at, room_name)
                     for index, message in enumerate(data['messages'])]
        previous = self.cursor(account, token_type, target.channel_id)
        latest = max((int(item['meta']['message_id']) for item in envelopes),
                     default=int(previous) if previous else None)
        new_count = 0
        with self.connection:
            for item in envelopes:
                encoded = json.dumps(item, ensure_ascii=False, separators=(',', ':'))
                cursor = self.connection.execute(
                    'INSERT OR IGNORE INTO collected_items(item_uid,collected_date,envelope_json) '
                    'VALUES(?,?,?)',
                    (item['item_uid'], collected_at[:10], encoded),
                )
                new_count += cursor.rowcount
            if latest is not None and (previous is None or latest > int(previous)):
                self.connection.execute(
                    'INSERT INTO collect_cursors(account,token_type,channel_id,last_message_id) '
                    'VALUES(?,?,?,?) ON CONFLICT(account,token_type,channel_id) '
                    'DO UPDATE SET last_message_id=excluded.last_message_id',
                    (account, token_type, target.channel_id, str(latest)),
                )
        return new_count

    def materialize(self, output_dir: Path) -> list[Path]:
        """Append only missing complete lines, preserving consumer byte offsets."""
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        if os.name != 'nt':
            output_dir.chmod(0o700)
        dates = [row[0] for row in self.connection.execute(
            'SELECT DISTINCT collected_date FROM collected_items ORDER BY collected_date'
        )]
        written = []
        for day in dates:
            destination = output_dir / f'discord-{day}.jsonl'
            existing = set()
            if destination.exists():
                with destination.open('rb+') as stream:
                    while True:
                        offset = stream.tell()
                        line = stream.readline()
                        if not line:
                            break
                        if not line.endswith(b'\n'):
                            stream.truncate(offset)
                            break
                        existing.add(json.loads(line)['item_uid'])
            descriptor = os.open(destination, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
            with os.fdopen(descriptor, 'ab') as stream:
                for row in self.connection.execute(
                        'SELECT item_uid,envelope_json FROM collected_items WHERE collected_date=? '
                        'ORDER BY rowid', (day,)):
                    if row[0] not in existing:
                        stream.write(row[1].encode('utf-8') + b'\n')
                stream.flush()
                os.fsync(stream.fileno())
            if os.name != 'nt':
                destination.chmod(0o600)
            written.append(destination)
        return written


def collect(settings: CollectSettings, config: Optional[ConfigManager] = None,
            unattended: bool = False) -> dict:
    """Collect configured channels with per-channel DCE message-ID cursors."""
    config = config or ConfigManager()
    account = settings.account or config.active_account
    token_type = settings.token_type or config.get_token_type(account)
    token = config.get_token() if account == config.active_account else config.get_account_token(account)
    if not token:
        raise ValueError(f'계정 {account}의 토큰이 없습니다. 먼저 accounts --add를 실행하세요.')
    if unattended:
        if not is_verified_install(config):
            raise RuntimeError('무인 수집에는 사전 설치·검증된 DCE가 필요합니다. '
                               '사용자 세션에서 collect를 한 번 직접 실행하세요.')
    else:
        install_latest(config)
    settings.raw_dir.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        settings.raw_dir.chmod(0o700)
    collected_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    completed = {}
    failed = {}
    with CollectorStore(settings.database) as store:
        for target in settings.targets:
            raw_path = None
            try:
                raw_path = settings.raw_dir / target.channel_id / f'{uuid4().hex}.json'
                raw_path.parent.mkdir(parents=True, exist_ok=True)
                if os.name != 'nt':
                    raw_path.parent.chmod(0o700)
                exporter = Exporter(config, token_type=token_type)
                exporter._token = token
                exporter.export_channel(ExportOptions(
                    channel_id=target.channel_id, export_format=ExportFormat.JSON,
                    output_path=raw_path,
                    after=store.cursor(account, token_type, target.channel_id), utc=True,
                ), lambda event: None)
                if os.name != 'nt':
                    raw_path.chmod(0o600)
                new_count = store.ingest(
                    account, token_type, target, raw_path, collected_at,
                )
                completed[target.channel_id] = new_count
                if new_count == 0:
                    raw_path.unlink(missing_ok=True)
            except Exception as exc:
                if raw_path is not None:
                    raw_path.unlink(missing_ok=True)
                failed[target.channel_id] = sanitize_error_message(str(exc), token)
                if getattr(exc, 'code', None) == ErrorCode.AUTH:
                    break
        paths = store.materialize(settings.output_dir)
    return {'new_items': sum(completed.values()), 'completed': completed,
            'failed': failed, 'paths': paths}
