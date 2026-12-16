#!/usr/bin/env python3
"""
Discord Exporter CLI - A wrapper for DiscordChatExporter.Cli

A cross-platform tool to easily export Discord chat logs.
"""

import argparse
import getpass
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Optional

from . import __version__
from .collect import collect, load_settings
from .config import ConfigManager
from .dce_install import install_latest
from .exporter import (
    DCENotFoundError,
    Exporter,
    ExportError,
    ExportOptions,
    TokenNotConfiguredError,
)
from .jobs import JobEvent, run_channels
from .store import ExportCursorStore, SyncStore, after_timestamp
from .utils import (
    ExportFormat,
    parse_date,
    parse_discord_url,
    sanitize_error_message,
    validate_channel_id,
    validate_guild_id,
)


def print_error(message: str) -> None:
    """Print an error message to stderr."""
    print(f"Error: {message}", file=sys.stderr)


def print_success(message: str) -> None:
    """Print a success message."""
    print(f"✓ {message}")


def prompt_for_token() -> str:
    """Prompt user for Discord token securely."""
    print("\n디스코드 토큰이 설정되어 있지 않습니다.")
    print("토큰을 입력해 주세요 (입력 내용은 표시되지 않습니다):")
    print()

    try:
        token = getpass.getpass("Discord Token: ")
        if not token.strip():
            print_error("토큰이 입력되지 않았습니다.")
            sys.exit(1)
        return token.strip()
    except KeyboardInterrupt:
        print("\n취소되었습니다.")
        sys.exit(1)


def prompt_for_dce_path() -> str:
    """Prompt user for DCE path."""
    print("\nDiscordChatExporter.Cli 경로가 설정되어 있지 않습니다.")
    print("실행 파일의 전체 경로를 입력해 주세요:")
    print()
    print("예시:")
    print("  macOS: ~/Downloads/DiscordChatExporter.Cli.osx-arm64/DiscordChatExporter.Cli")
    print("  Windows: C:\\Tools\\DiscordChatExporter\\DiscordChatExporter.Cli.exe")
    print()

    try:
        path = input("DCE Path: ").strip()
        if not path:
            print_error("경로가 입력되지 않았습니다.")
            sys.exit(1)

        # Expand user path
        expanded = Path(path).expanduser()
        if not expanded.exists():
            print_error(f"파일을 찾을 수 없습니다: {expanded}")
            sys.exit(1)

        return str(expanded)
    except KeyboardInterrupt:
        print("\n취소되었습니다.")
        sys.exit(1)


def ensure_configured(config: ConfigManager) -> None:
    """Ensure token and DCE path are configured."""
    # Check token
    if not config.get_token():
        token = prompt_for_token()
        config.set_token(token)
        print_success("토큰이 저장되었습니다.")

    # Check DCE path
    if not config.get_dce_path():
        dce_path = prompt_for_dce_path()
        config.set_dce_path(dce_path)
        print_success("DCE 경로가 저장되었습니다.")


def cmd_setup(args: argparse.Namespace) -> int:
    """Handle setup command."""
    config = ConfigManager()

    print("Discord Exporter 설정")
    print("=" * 40)

    # Token setup
    current_token = config.get_token()
    try:
        if current_token:
            masked = config.mask_token(current_token)
            print(f"현재 토큰: {masked}")
            change = input("토큰을 변경하시겠습니까? (y/N): ").strip().lower()
            if change == 'y':
                token = prompt_for_token()
                config.set_token(token, args.token_type or config.get_token_type())
                print_success("토큰이 저장되었습니다.")
        else:
            token = prompt_for_token()
            config.set_token(token, args.token_type or 'user')
            print_success("토큰이 저장되었습니다.")
    except RuntimeError as exc:
        print_error(str(exc))
        return 1

    # DCE path setup
    if args.dce_path:
        expanded = Path(args.dce_path).expanduser()
        if not expanded.exists():
            print_error(f"파일을 찾을 수 없습니다: {expanded}")
            return 1
        config.set_dce_path(str(expanded))
        print_success("DCE 경로가 저장되었습니다.")
    else:
        current_path = config.get_dce_path()
        if current_path:
            print(f"현재 DCE 경로: {current_path}")
            change = input("경로를 변경하시겠습니까? (y/N): ").strip().lower()
            if change == 'y':
                dce_path = prompt_for_dce_path()
                config.set_dce_path(dce_path)
                print_success("DCE 경로가 저장되었습니다.")
        else:
            dce_path = prompt_for_dce_path()
            config.set_dce_path(dce_path)
            print_success("DCE 경로가 저장되었습니다.")

    print()
    print(f"설정 파일 위치: {config.get_config_path()}")
    return 0


def cmd_accounts(args: argparse.Namespace) -> int:
    """Manage named keychain entries without accepting tokens in argv."""
    config = ConfigManager()
    try:
        if args.add:
            token = prompt_for_token()
            config.set_account_token(args.add, token, args.token_type or 'user')
            config.set_active_account(args.add)
            print_success(f"계정 {args.add} 저장 및 선택 완료")
        elif args.use:
            config.set_active_account(args.use)
            print_success(f"계정 {args.use} 선택 완료")
        else:
            for name in config.list_accounts():
                marker = "*" if name == config.active_account else " "
                print(f"{marker} {name} ({config.get_token_type(name)})")
    except (RuntimeError, ValueError) as exc:
        print_error(str(exc))
        return 1
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    """Incrementally import selected server or DM channels into local SQLite."""
    config = ConfigManager()
    account = args.account or config.active_account
    try:
        channel_ids = [validate_channel_id(value) for value in args.channel_id]
        token = config.get_account_token(account) if args.account else config.get_token()
        if not token:
            print_error(f"계정 {account}의 토큰이 없습니다. accounts --add로 등록하세요.")
            return 1
        if not config.get_dce_path():
            install_latest(config)
        database = Path(args.database) if args.database else config.get_config_path() / 'sync.sqlite3'
        ingested_counts = {}
        with SyncStore(database) as store:
            def export(channel_id: str) -> Path:
                state = store.get_state(account, channel_id)
                with tempfile.TemporaryDirectory(prefix='discord-sync-') as temporary:
                    output = Path(temporary) / f'{channel_id}.json'
                    if args.token_type or args.account:
                        exporter = Exporter(
                            config, token_type=args.token_type or config.get_token_type(account),
                        )
                    else:
                        exporter = Exporter(config)
                    exporter._token = token
                    exporter.export_channel(ExportOptions(
                        channel_id=channel_id, export_format=ExportFormat.JSON,
                        output_path=output, after=after_timestamp(state.last_timestamp),
                    ))
                    ingested_counts[channel_id] = store.ingest_export(account, channel_id, output)
                return database

            def report(event: JobEvent) -> None:
                if event.status == 'started':
                    print(f'[{event.index}/{event.total}] 채널 {event.channel_id} 동기화 중')
                elif event.status == 'completed':
                    print_success(f'[{event.index}/{event.total}] {ingested_counts[event.channel_id]}개 메시지 저장')
                elif event.status == 'failed':
                    safe = sanitize_error_message(str(event.error), token)
                    print_error(f'[{event.index}/{event.total}] 채널 {event.channel_id}: {safe}')

            result = run_channels(channel_ids, export, report)
        print(f'동기화 완료: {len(result.completed)}/{len(channel_ids)}개 채널 · {database}')
        return 1 if result.failed else 0
    except (ValueError, RuntimeError, OSError) as exc:
        print_error(sanitize_error_message(str(exc), token if 'token' in locals() else None))
        return 1


def cmd_collect(args: argparse.Namespace) -> int:
    """Collect configured channels into date-partitioned signal-hub JSONL."""
    try:
        settings = load_settings(Path(args.config))
        result = collect(settings, unattended=args.unattended)
    except (ValueError, OSError, RuntimeError) as exc:
        print_error(str(exc))
        return 1
    print(json.dumps({
        'new_items': result['new_items'],
        'completed_channels': len(result['completed']),
        'failed_channels': result['failed'],
        'paths': [str(path) for path in result['paths']],
    }, ensure_ascii=False))
    return 1 if result['failed'] else 0


def exporter_for_args(config: ConfigManager, args: argparse.Namespace) -> Exporter:
    """Use a one-command token kind override without changing saved settings."""
    token_type = getattr(args, 'token_type', None)
    return Exporter(config, token_type=token_type) if token_type else Exporter(config)


def export_since_last(config: ConfigManager, args: argparse.Namespace,
                      channel_id: str) -> dict:
    """Export a JSON delta and commit its message-ID cursor after validation."""
    if args.after or args.before:
        raise ValueError('--since-last는 --after/--before와 함께 사용할 수 없습니다.')
    if args.format and args.format.lower() != 'json':
        raise ValueError('--since-last는 JSON 형식만 지원합니다.')
    if not config.get_token():
        raise TokenNotConfiguredError('토큰이 없습니다. 먼저 setup 또는 accounts --add를 실행하세요.')
    if not config.get_dce_path():
        install_latest(config)
    account = config.active_account
    token_type = args.token_type or config.get_token_type()
    options = parse_common_export_options(args)
    options.channel_id = channel_id
    options.export_format = ExportFormat.JSON
    database = config.get_config_path() / 'export-cursors.sqlite3'
    with ExportCursorStore(database) as store:
        previous = store.get(account, token_type, channel_id)
        options.after = previous
        path = exporter_for_args(config, args).export_channel(options, lambda event: None)
        result = store.advance_from_json(account, token_type, channel_id, path)
    return {
        'schema_version': 1,
        'channel_id': channel_id,
        'path': str(path.resolve()),
        'message_count': result.message_count,
        'previous_message_id': previous,
        'last_message_id': result.last_message_id,
    }


def cmd_export(args: argparse.Namespace) -> int:
    """Handle export command."""
    config = ConfigManager()
    if not args.since_last:
        ensure_configured(config)

    # Determine channel ID
    channel_id: Optional[str] = None
    if args.url:
        try:
            _, channel_id = parse_discord_url(args.url)
        except ValueError as e:
            print_error(str(e))
            return 1
    elif args.channel_id:
        try:
            channel_id = validate_channel_id(args.channel_id)
        except ValueError as e:
            print_error(str(e))
            return 1
    else:
        print_error("--url 또는 --channel-id 중 하나를 지정해야 합니다.")
        return 1


    try:
        options = parse_common_export_options(args)
    except ValueError as e:
        print_error(str(e))
        return 1
    options.channel_id = channel_id

    if args.since_last:
        try:
            print(json.dumps(export_since_last(config, args, channel_id), ensure_ascii=False))
            return 0
        except (ExportError, DCENotFoundError, TokenNotConfiguredError,
                ValueError, OSError, RuntimeError) as exc:
            print_error(sanitize_error_message(str(exc), config.get_token()))
            return 1

    try:
        exporter = exporter_for_args(config, args)
        output_path = exporter.export_channel(options)
        print_success(f"내보내기 완료: {output_path}")
        return 0
    except (ExportError, DCENotFoundError, TokenNotConfiguredError) as e:
        print_error(str(e))
        return 1


def cmd_export_batch(args: argparse.Namespace) -> int:
    """Run selected channel IDs with the same job runner as the GUI."""
    config = ConfigManager()
    if not args.since_last:
        ensure_configured(config)
    try:
        channel_ids = [validate_channel_id(value) for value in args.channel_id]
        options = parse_common_export_options(args)
    except ValueError as exc:
        print_error(str(exc))
        return 1

    if args.since_last:
        completed_by_channel = {}

        def export_delta(channel_id: str) -> Path:
            result = export_since_last(config, args, channel_id)
            completed_by_channel[channel_id] = result
            return Path(result['path'])

        job = run_channels(channel_ids, export_delta, lambda event: None)
        completed = [completed_by_channel[channel_id] for channel_id in channel_ids
                     if channel_id in job.completed]
        failed = [{'channel_id': channel_id,
                   'error': sanitize_error_message(str(error), config.get_token())}
                  for channel_id, error in job.failed.items()]
        print(json.dumps({'schema_version': 1, 'results': completed, 'failed': failed},
                         ensure_ascii=False))
        return 1 if failed else 0

    def export(channel_id: str) -> Path:
        exporter = exporter_for_args(config, args)
        return exporter.export_channel(replace(options, channel_id=channel_id))

    def report(event: JobEvent) -> None:
        if event.status == 'started':
            print(f'[{event.index}/{event.total}] 채널 {event.channel_id} 내보내기 중')
        elif event.status == 'completed':
            print_success(f'[{event.index}/{event.total}] {event.path}')
        elif event.status == 'failed':
            safe = sanitize_error_message(str(event.error), config.get_token())
            print_error(f'[{event.index}/{event.total}] 채널 {event.channel_id}: {safe}')

    result = run_channels(channel_ids, export, report)
    print(f'완료: {len(result.completed)}/{len(channel_ids)}개')
    return 1 if result.failed else 0


def cmd_exportguild(args: argparse.Namespace) -> int:
    """Handle exportguild command."""
    config = ConfigManager()
    ensure_configured(config)

    guild_id: Optional[str] = None
    if args.url:
        try:
            guild_id, _ = parse_discord_url(args.url)
            if not guild_id:
                print_error("URL에서 서버 ID를 찾을 수 없습니다.")
                return 1
        except ValueError as e:
            print_error(str(e))
            return 1
    elif args.guild_id:
        try:
            guild_id = validate_guild_id(args.guild_id)
        except ValueError as e:
            print_error(str(e))
            return 1
    else:
        print_error("--url 또는 --guild-id 중 하나를 지정해야 합니다.")
        return 1

    try:
        options = parse_common_export_options(args)
    except ValueError as e:
        print_error(str(e))
        return 1
    options.guild_id = guild_id

    try:
        exporter = exporter_for_args(config, args)
        output_path = exporter.export_guild(options)
        print_success(f"서버 내보내기 완료: {output_path}")
        return 0
    except (ExportError, DCENotFoundError, TokenNotConfiguredError) as e:
        print_error(str(e))
        return 1


def cmd_exportdm(args: argparse.Namespace) -> int:
    """Handle exportdm command."""
    config = ConfigManager()
    ensure_configured(config)

    try:
        options = parse_common_export_options(args)
    except ValueError as e:
        print_error(str(e))
        return 1
    # DM channels have no threads; drop include_threads even if the user
    # passed it, to match legacy behavior and avoid a DCE error.
    options.include_threads = None

    try:
        exporter = exporter_for_args(config, args)
        output_path = exporter.export_dm(options)
        print_success(f"DM 내보내기 완료: {output_path}")
        return 0
    except (ExportError, DCENotFoundError, TokenNotConfiguredError) as e:
        print_error(str(e))
        return 1


def cmd_list_guilds(args: argparse.Namespace) -> int:
    """Handle list-guilds command."""
    config = ConfigManager()
    ensure_configured(config)

    try:
        exporter = exporter_for_args(config, args)
        output = exporter.list_guilds()
        print(output)
        return 0
    except (ExportError, DCENotFoundError, TokenNotConfiguredError) as e:
        print_error(str(e))
        return 1


def cmd_list_channels(args: argparse.Namespace) -> int:
    """Handle list-channels command."""
    config = ConfigManager()
    ensure_configured(config)

    # Determine guild ID
    guild_id: Optional[str] = None

    if args.url:
        try:
            guild_id, _ = parse_discord_url(args.url)
            if not guild_id:
                print_error("URL에서 서버 ID를 찾을 수 없습니다.")
                return 1
        except ValueError as e:
            print_error(str(e))
            return 1
    elif args.guild_id:
        try:
            guild_id = validate_guild_id(args.guild_id)
        except ValueError as e:
            print_error(str(e))
            return 1
    else:
        print_error("--url 또는 --guild-id 중 하나를 지정해야 합니다.")
        return 1

    try:
        exporter = exporter_for_args(config, args)
        output = exporter.list_channels(guild_id)
        print(output)
        return 0
    except (ExportError, DCENotFoundError, TokenNotConfiguredError) as e:
        print_error(str(e))
        return 1


def cmd_list_dm(args: argparse.Namespace) -> int:
    """Handle list-dm command."""
    config = ConfigManager()
    ensure_configured(config)

    try:
        exporter = exporter_for_args(config, args)
        output = exporter.list_dm_channels()
        print(output)
        return 0
    except (ExportError, DCENotFoundError, TokenNotConfiguredError) as e:
        print_error(str(e))
        return 1


# Formats accepted by `-f/--format`. These are the user-facing strings;
# ExportFormat.from_string() resolves aliases and case-insensitivity, so we
# keep this list for argparse help/tab completion without restricting it.
CLI_FORMATS = [
    'html', 'html-dark', 'html-light',
    'txt', 'json', 'csv',
    'md', 'obsidian',
]


def add_common_export_args(parser: argparse.ArgumentParser) -> None:
    """Add common export arguments to a parser."""
    parser.add_argument(
        '--token-type', choices=['user', 'bot'],
        help='이번 명령에 사용할 토큰 종류 (기본값: 저장된 계정 종류)',
    )
    parser.add_argument(
        '-f', '--format',
        default=None,
        help=(
            '출력 형식: ' + ', '.join(CLI_FORMATS) +
            ' (기본값: html, md/obsidian은 Obsidian-friendly Markdown)'
        ),
    )
    parser.add_argument(
        '-o', '--output-dir',
        help='출력 디렉터리 경로 (기본값: 현재 디렉터리)'
    )
    parser.add_argument(
        '--after',
        help='이 날짜 이후의 메시지만 내보내기 (형식: YYYY-MM-DD)'
    )
    parser.add_argument(
        '--before',
        help='이 날짜 이전의 메시지만 내보내기 (형식: YYYY-MM-DD)'
    )
    parser.add_argument(
        '--media',
        action='store_true',
        help='첨부파일과 이미지도 함께 다운로드'
    )
    parser.add_argument(
        '--include-threads',
        choices=['none', 'active', 'all'],
        help='스레드 포함 여부: none, active, all'
    )


def parse_common_export_options(args: argparse.Namespace) -> ExportOptions:
    """
    Parse shared export options (format + date range + output_dir + media)
    from argparse into an ExportOptions instance.

    Raises:
        ValueError: If format or date strings are invalid. The caller is
                    responsible for catching and printing the error.
    """
    export_format = ExportFormat.from_string(args.format or 'html')

    after = parse_date(args.after) if args.after else None
    before = parse_date(args.before) if args.before else None

    return ExportOptions(
        export_format=export_format,
        output_dir=Path(args.output_dir) if args.output_dir else None,
        after=after,
        before=before,
        media=args.media,
        include_threads=getattr(args, 'include_threads', None),
    )


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser."""
    parser = argparse.ArgumentParser(
        prog='discord-exporter',
        description='Discord 채팅 로그를 쉽게 내보내기 위한 CLI 도구',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  # 초기 설정
  discord-exporter setup

  # 채널 URL로 내보내기
  discord-exporter export --url "https://discord.com/channels/123/456" --format html

  # 채널 ID로 내보내기
  discord-exporter export --channel-id 1234567890123456789 --format txt

  # 날짜 범위 지정
  discord-exporter export --channel-id 123 --after "2024-01-01" --before "2024-12-31"

  # 서버 전체 내보내기
  discord-exporter exportguild --guild-id 1234567890123456789

  # DM 전체 내보내기
  discord-exporter exportdm --format json
        """
    )

    parser.add_argument(
        '-v', '--version',
        action='version',
        version=f'%(prog)s {__version__}'
    )

    subparsers = parser.add_subparsers(
        dest='command',
        title='명령어',
        description='사용 가능한 명령어'
    )

    # Setup command
    setup_parser = subparsers.add_parser(
        'setup',
        help='토큰과 DCE 경로 설정'
    )
    setup_parser.add_argument(
        '--dce-path',
        help='DiscordChatExporter.Cli 실행 파일 경로'
    )
    setup_parser.add_argument('--token-type', choices=['user', 'bot'],
                              help='저장할 토큰 종류 (기본값: user)')
    setup_parser.set_defaults(func=cmd_setup)

    accounts_parser = subparsers.add_parser('accounts', help='키체인 계정 추가·선택·조회')
    accounts_action = accounts_parser.add_mutually_exclusive_group()
    accounts_action.add_argument('--add', metavar='NAME', help='새 계정 토큰을 숨겨서 입력')
    accounts_action.add_argument('--use', metavar='NAME', help='등록된 계정 선택')
    accounts_parser.add_argument('--token-type', choices=['user', 'bot'],
                                 help='--add로 저장할 토큰 종류 (기본값: user)')
    accounts_parser.set_defaults(func=cmd_accounts)

    sync_parser = subparsers.add_parser('sync', help='채널 JSON을 SQLite에 증분 동기화')
    sync_parser.add_argument('-c', '--channel-id', action='append', required=True,
                             help='서버 또는 DM 채널 ID (여러 번 지정 가능)')
    sync_parser.add_argument('--account', help='키체인 계정 이름 (기본: 현재 계정)')
    sync_parser.add_argument('--database', help='SQLite 파일 경로')
    sync_parser.add_argument('--token-type', choices=['user', 'bot'],
                             help='이번 동기화에 사용할 토큰 종류')
    sync_parser.set_defaults(func=cmd_sync)

    collect_parser = subparsers.add_parser(
        'collect', help='설정된 Discord 채널을 증분 수집해 공통 봉투 JSONL 생성',
    )
    collect_parser.add_argument(
        '--config', default=str(Path.home() / '.discord-exporter' / 'collect.json'),
        help='채널·출력 경로 설정 JSON (기본값: ~/.discord-exporter/collect.json)',
    )
    collect_parser.add_argument(
        '--since-last', action='store_true',
        help='채널별 마지막 메시지 이후만 수집 (collect의 기본 동작)',
    )
    collect_parser.add_argument(
        '--unattended', action='store_true',
        help='예약 실행: 사전 설치·검증된 DCE만 사용하고 자동 다운로드하지 않음',
    )
    collect_parser.set_defaults(func=cmd_collect)

    # Export command
    export_parser = subparsers.add_parser(
        'export',
        help='단일 채널 내보내기'
    )
    export_input = export_parser.add_mutually_exclusive_group(required=True)
    export_input.add_argument(
        '--url',
        help='Discord 채널 URL'
    )
    export_input.add_argument(
        '-c', '--channel-id',
        help='Discord 채널 ID'
    )
    add_common_export_args(export_parser)
    export_parser.add_argument('--since-last', action='store_true',
                               help='마지막 메시지 ID 이후만 JSON으로 내보내기')
    export_parser.set_defaults(func=cmd_export)

    batch_parser = subparsers.add_parser(
        'export-batch', help='여러 채널을 순서대로 내보내기'
    )
    batch_parser.add_argument('-c', '--channel-id', action='append', required=True,
                              help='채널 ID (여러 번 지정 가능)')
    add_common_export_args(batch_parser)
    batch_parser.add_argument('--since-last', action='store_true',
                              help='각 채널의 마지막 메시지 ID 이후만 JSON으로 내보내기')
    batch_parser.set_defaults(func=cmd_export_batch)

    # Export guild command
    exportguild_parser = subparsers.add_parser(
        'exportguild',
        help='서버(길드)의 모든 채널 내보내기'
    )
    guild_input = exportguild_parser.add_mutually_exclusive_group(required=True)
    guild_input.add_argument(
        '--url',
        help='Discord 서버 URL (아무 채널 URL)'
    )
    guild_input.add_argument(
        '-g', '--guild-id',
        help='Discord 서버(길드) ID'
    )
    add_common_export_args(exportguild_parser)
    exportguild_parser.set_defaults(func=cmd_exportguild)

    # Export DM command
    exportdm_parser = subparsers.add_parser(
        'exportdm',
        help='모든 DM 채널 내보내기'
    )
    add_common_export_args(exportdm_parser)
    exportdm_parser.set_defaults(func=cmd_exportdm)

    # List guilds command
    list_guilds_parser = subparsers.add_parser(
        'list-guilds',
        help='접근 가능한 서버 목록 조회'
    )
    list_guilds_parser.add_argument('--token-type', choices=['user', 'bot'])
    list_guilds_parser.set_defaults(func=cmd_list_guilds)

    # List channels command
    list_channels_parser = subparsers.add_parser(
        'list-channels',
        help='서버의 채널 목록 조회'
    )
    list_channels_parser.add_argument('--token-type', choices=['user', 'bot'])
    channels_input = list_channels_parser.add_mutually_exclusive_group(required=True)
    channels_input.add_argument(
        '--url',
        help='Discord 서버 URL'
    )
    channels_input.add_argument(
        '-g', '--guild-id',
        help='Discord 서버(길드) ID'
    )
    list_channels_parser.set_defaults(func=cmd_list_channels)

    # List DM command
    list_dm_parser = subparsers.add_parser(
        'list-dm',
        help='DM 채널 목록 조회'
    )
    list_dm_parser.add_argument('--token-type', choices=['user', 'bot'])
    list_dm_parser.set_defaults(func=cmd_list_dm)

    return parser


def main() -> int:
    """Main entry point."""
    parser = create_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 0

    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
