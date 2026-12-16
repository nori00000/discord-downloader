"""
Core exporter functionality for Discord Exporter.

Handles the actual invocation of DiscordChatExporter.Cli.
"""

import os
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Optional

from .config import ConfigManager
from .core.errors import ErrorCode, classify_dce_error
from .utils import (
    ExportFormat,
    LogCallback,
    LogEvent,
    LogLevel,
    convert_json_to_markdown,
    default_log_callback,
    generate_guild_output_filename,
    parse_dce_error,
    sanitize_error_message,
    validate_dce_executable,
    validate_output_directory,
)


@dataclass
class ExportOptions:
    """Options for export operations."""
    channel_id: Optional[str] = None
    guild_id: Optional[str] = None
    export_format: ExportFormat = ExportFormat.HTML_DARK
    output_path: Optional[Path] = None
    output_dir: Optional[Path] = None
    after: Optional[str] = None
    before: Optional[str] = None
    media: bool = False
    include_threads: Optional[str] = None  # none, active, all
    utc: bool = False


class ExportError(Exception):
    """Exception raised when export fails."""

    def __init__(self, message: str, code: ErrorCode = ErrorCode.UNKNOWN):
        super().__init__(message)
        self.code = code


class ExportCancelled(ExportError):
    """The user stopped an in-progress export."""


class DCENotFoundError(Exception):
    """Exception raised when DiscordChatExporter.Cli is not found."""
    pass


class TokenNotConfiguredError(Exception):
    """Exception raised when Discord token is not configured."""
    pass


class Exporter:
    """
    Handles exporting Discord chat logs via DiscordChatExporter.Cli.
    """

    def __init__(self, config: Optional[ConfigManager] = None,
                 token_type: Optional[str] = None):
        """
        Initialize the exporter.

        Args:
            config: Optional ConfigManager instance. Creates new one if not provided.
        """
        self.config = config or ConfigManager()
        self.token_type = token_type or self.config.get_token_type()
        if self.token_type not in ('user', 'bot'):
            raise ValueError('토큰 종류는 user 또는 bot이어야 합니다.')
        self._token: Optional[str] = None
        self._dce_path: Optional[str] = None
        self._current_process: Optional[subprocess.Popen] = None
        self._cancelled = False
        self._last_error_code = ErrorCode.UNKNOWN

    def cancel(self):
        """Cancel the current export operation."""
        self._cancelled = True
        if self._current_process:
            try:
                self._current_process.terminate()
                # Give it a moment, then force kill if needed
                try:
                    self._current_process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self._current_process.kill()
            except Exception:
                pass

    def is_cancelled(self) -> bool:
        """Check if export was cancelled."""
        return self._cancelled

    def reset(self):
        """Reset cancel state for new export."""
        self._cancelled = False
        self._current_process = None
        self._last_error_code = ErrorCode.UNKNOWN

    @staticmethod
    def _prepare_output_dir(path) -> Path:
        """
        Validate and create output directory, raising a friendly ExportError
        if the path is invalid (missing parent, no write permission, etc.).

        Args:
            path: The desired output directory (str or Path).

        Returns:
            A ready-to-use Path object for the output directory.

        Raises:
            ExportError: If the path cannot be used (not a directory, no
                         permission, or parent does not exist).
        """
        if path is None:
            return Path.cwd()

        path_str = str(path)
        ok, error = validate_output_directory(path_str)
        if not ok:
            raise ExportError(error)

        return Path(path_str).expanduser() if path_str else Path.cwd()

    def _get_token(self) -> str:
        """Get the Discord token, raising if not configured."""
        if self._token:
            return self._token

        token = self.config.get_token()
        if not token:
            raise TokenNotConfiguredError(
                "Discord token is not configured. Please run setup first."
            )
        self._token = token
        return token

    def _get_dce_path(self) -> str:
        """
        Get the DCE executable path, raising if not found or not executable.

        Validates both existence and execute permission (POSIX) so users see
        a clear error at export-start rather than an opaque subprocess failure.
        """
        if self._dce_path:
            return self._dce_path

        dce_path = self.config.get_dce_path()
        if not dce_path:
            raise DCENotFoundError(
                "DiscordChatExporter.Cli not found. "
                "Please set DCE_PATH environment variable or configure via setup."
            )

        ok, error = validate_dce_executable(dce_path)
        if not ok:
            raise DCENotFoundError(error)

        self._dce_path = dce_path
        return dce_path

    def _build_command(
        self,
        subcommand: str,
        options: ExportOptions
    ) -> list[str]:
        """
        Build the DCE command with arguments.

        Args:
            subcommand: The DCE subcommand (export, exportguild, exportdm).
            options: Export options.

        Returns:
            List of command arguments.
        """
        dce_path = self._get_dce_path()
        cmd = [dce_path, subcommand]
        if self.token_type == 'bot':
            cmd.append('--bot')

        # Channel or Guild ID
        if options.channel_id:
            cmd.extend(['-c', options.channel_id])
        if options.guild_id:
            cmd.extend(['-g', options.guild_id])

        # Format (use get_dce_format for Markdown -> JSON conversion)
        cmd.extend(['-f', options.export_format.get_dce_format()])

        # Output path
        if options.output_path:
            cmd.extend(['-o', str(options.output_path)])

        # Date range
        if options.after:
            cmd.extend(['--after', options.after])
        if options.before:
            cmd.extend(['--before', options.before])
        if options.utc:
            cmd.append('--utc')

        # Media download
        if options.media:
            cmd.append('--media')

        # Thread inclusion
        if options.include_threads:
            cmd.extend(['--include-threads', options.include_threads])

        return cmd

    def _process_options(self) -> dict:
        """Keep the credential out of process arguments and hide Windows consoles."""
        return {
            'env': {**os.environ, 'DISCORD_TOKEN': self._get_token()},
            'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        }

    def _build_display_command(self, cmd: list[str]) -> str:
        """
        Build a display-safe command string with masked token.

        Args:
            cmd: The command list.

        Returns:
            Command string with token replaced by ******.
        """
        display_parts = []
        skip_next = False

        for arg in cmd:
            if skip_next:
                display_parts.append("******")
                skip_next = False
            elif arg == '-t':
                display_parts.append(arg)
                skip_next = True
            else:
                display_parts.append(arg)

        return ' '.join(display_parts)

    def _run_command_streaming(
        self,
        cmd: list[str],
        log_callback: LogCallback
    ) -> int:
        """
        Run DCE command with streaming output.

        Uses subprocess.Popen to stream stdout/stderr line by line.
        All output is sanitized before sending to callback.

        Args:
            cmd: The command to run.
            log_callback: Callback function for log events.

        Returns:
            Process return code.

        Raises:
            DCENotFoundError: If DCE executable not found.
            ExportError: If process fails.
        """
        # Get token for sanitization
        try:
            token = self._get_token()
        except TokenNotConfiguredError:
            token = None

        # Log the command (masked)
        display_cmd = self._build_display_command(cmd)
        log_callback(LogEvent(
            level=LogLevel.INFO,
            message=f"실행: {display_cmd}"
        ))

        try:
            # Start process with pipes.
            # Force UTF-8 so Windows CP1252 doesn't corrupt Korean paths or
            # non-ASCII channel names; errors='replace' prevents UnicodeDecodeError
            # from killing the streaming reader on unexpected bytes.
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,  # Line buffered
                **self._process_options(),
            )

            # Store reference for cancellation
            self._current_process = process

            # Read stdout and stderr in separate threads
            stdout_lines = []
            stderr_lines = []

            def read_stdout():
                for line in process.stdout:
                    if self._cancelled:
                        break
                    line = line.rstrip('\n\r')
                    if line:
                        # Sanitize before logging
                        safe_line = sanitize_error_message(line, token)
                        stdout_lines.append(safe_line)

                        # Check for error patterns in stdout (DCE sometimes outputs errors here)
                        error_type, error_detail = parse_dce_error(safe_line)
                        if error_type != 'unknown':
                            log_callback(LogEvent(
                                level=LogLevel.ERROR,
                                message=safe_line
                            ))
                            log_callback(LogEvent(
                                level=LogLevel.ERROR,
                                message=f"▶ {error_detail}"
                            ))
                        else:
                            log_callback(LogEvent(
                                level=LogLevel.INFO,
                                message=safe_line
                            ))

            def read_stderr():
                for line in process.stderr:
                    if self._cancelled:
                        break
                    line = line.rstrip('\n\r')
                    if line:
                        # Sanitize before logging
                        safe_line = sanitize_error_message(line, token)
                        stderr_lines.append(safe_line)

                        # Check for known error patterns and provide detailed message
                        error_type, error_detail = parse_dce_error(safe_line)
                        if error_type != 'unknown':
                            # Show the original error line first
                            log_callback(LogEvent(
                                level=LogLevel.ERROR,
                                message=safe_line
                            ))
                            # Then show detailed explanation
                            log_callback(LogEvent(
                                level=LogLevel.ERROR,
                                message=f"▶ {error_detail}"
                            ))
                        else:
                            log_callback(LogEvent(
                                level=LogLevel.WARNING,
                                message=safe_line
                            ))

            # Start reader threads
            stdout_thread = threading.Thread(target=read_stdout, daemon=True)
            stderr_thread = threading.Thread(target=read_stderr, daemon=True)
            stdout_thread.start()
            stderr_thread.start()

            # Wait for process to complete
            process.wait()

            # Wait for reader threads
            stdout_thread.join(timeout=5)
            stderr_thread.join(timeout=5)

            # Clear process reference
            self._current_process = None

            # Check if cancelled
            if self._cancelled:
                return -1  # Indicate cancellation

            if process.returncode != 0:
                self._last_error_code = classify_dce_error("\n".join(stderr_lines + stdout_lines))

            return process.returncode

        except FileNotFoundError as e:
            raise DCENotFoundError(
                f"DCE 실행 파일을 찾을 수 없습니다: {cmd[0]}\n"
                "경로가 올바른지 확인하고, 실행 권한이 있는지 확인하세요."
            ) from e
        except Exception as e:
            # Sanitize any exception message
            safe_msg = sanitize_error_message(str(e), token)
            raise ExportError(f"실행 오류: {safe_msg}") from e

    def _run_command(self, cmd: list[str]) -> subprocess.CompletedProcess:
        """
        Run a DCE command and handle the result.

        Args:
            cmd: The command to run.

        Returns:
            The completed process.

        Raises:
            ExportError: If the command fails.
        """
        # Get token for sanitization
        try:
            token = self._get_token()
        except TokenNotConfiguredError:
            token = None

        # Create a display command with masked token
        display_cmd = []
        skip_next = False
        for arg in cmd:
            if skip_next:
                display_cmd.append('<TOKEN>')
                skip_next = False
            elif arg == '-t':
                display_cmd.append(arg)
                skip_next = True
            else:
                display_cmd.append(arg)

        print(f"Running: {' '.join(display_cmd)}")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=3600,  # 1 hour timeout for large exports
                **self._process_options(),
            )

            if result.returncode != 0:
                stderr = sanitize_error_message(result.stderr, token)
                stdout = sanitize_error_message(result.stdout, token)
                raise ExportError(
                    f"Export failed with code {result.returncode}.\n"
                    f"Output: {stdout}\n"
                    f"Error: {stderr}",
                    code=classify_dce_error(stderr + "\n" + stdout),
                )

            return result

        except subprocess.TimeoutExpired as e:
            raise ExportError("Export timed out after 1 hour") from e
        except FileNotFoundError as e:
            raise DCENotFoundError(
                f"Could not execute DCE at: {cmd[0]}\n"
                "Please verify the path is correct and the file is executable."
            ) from e
        except ExportError:
            raise
        except Exception as e:
            sanitized_msg = sanitize_error_message(str(e), token)
            raise ExportError(f"Export failed: {sanitized_msg}") from e

    def export_channel(
        self,
        options: ExportOptions,
        log_callback: Optional[LogCallback] = None
    ) -> Path:
        """
        Export a single Discord channel.

        Args:
            options: Export options including channel_id.
            log_callback: Optional callback for streaming logs.
                         If None, uses default print-based callback.

        Returns:
            Path to the exported file.

        Raises:
            ExportError: If export fails.
            ValueError: If channel_id is not provided.
        """
        if not options.channel_id:
            raise ValueError("channel_id is required for channel export")

        # Use default callback if none provided
        callback = log_callback or default_log_callback

        if not options.output_path:
            return self._export_default_channel(options, callback, bool(log_callback))

        # Check if Markdown conversion is needed
        is_markdown = options.export_format == ExportFormat.MARKDOWN
        uses_default_markdown_path = is_markdown and not options.output_path
        uses_default_output_path = not options.output_path
        existing_json_paths: set[Path] = set()
        existing_output_files: dict[Path, tuple[int, int]] = {}

        # Use DCE's naming pattern for readable filenames
        # %C = channel name, which includes thread/forum post titles
        if not options.output_path:
            output_dir = self._prepare_output_dir(options.output_dir)

            if is_markdown:
                # For Markdown: DCE exports JSON, then we convert
                options.output_path = output_dir / "%C.json"
            else:
                # Pattern: ChannelName.extension (DCE handles special chars)
                options.output_path = output_dir / f"%C{options.export_format.get_extension()}"
        elif is_markdown:
            # An explicit Markdown export path is a JSON path for DCE.  Keep
            # its validated parent available for the JSON -> Markdown
            # post-processing.
            output_dir = self._prepare_output_dir(Path(options.output_path).parent)

        if uses_default_markdown_path:
            # DCE expands %C, so its final filename is unknown until after the
            # export.  Record the directory contents first: a pre-existing
            # JSON can have any mtime (including one in the future), and must
            # never be selected for conversion or removed as a side effect.
            # If DCE overwrites an existing path, that cannot be distinguished
            # after the fact; leaving it out of this run's candidates still
            # prevents this post-processing step from deleting it.
            existing_json_paths = set(output_dir.glob("*.json"))
        elif uses_default_output_path:
            extension = options.export_format.get_extension()
            existing_output_files = {
                path: (path.stat().st_mtime_ns, path.stat().st_size)
                for path in output_dir.glob(f"*{extension}") if path.is_file()
            }

        callback(LogEvent(
            level=LogLevel.INFO,
            message=f"채널 내보내기 시작: {options.channel_id}"
        ))

        if is_markdown:
            callback(LogEvent(
                level=LogLevel.INFO,
                message="Markdown 형식: JSON → MD 변환 예정"
            ))

        cmd = self._build_command('export', options)

        # Use streaming if callback provided, otherwise use blocking
        if log_callback:
            return_code = self._run_command_streaming(cmd, callback)

            # Check if cancelled first (return code -1)
            if self._cancelled:
                callback(LogEvent(
                    level=LogLevel.WARNING,
                    message="내보내기가 중지되었습니다."
                ))
                raise ExportCancelled("내보내기가 중지되었습니다.")

            if return_code != 0:
                raise ExportError(
                    f"내보내기 실패 (종료 코드: {return_code})",
                    code=self._last_error_code,
                )
        else:
            result = self._run_command(cmd)
            # Print output (sanitized)
            token = self._get_token()
            if result.stdout:
                print(sanitize_error_message(result.stdout, token))

        # Convert JSON to Markdown if needed
        final_path = options.output_path
        if uses_default_output_path and not is_markdown:
            extension = options.export_format.get_extension()
            created_files = [
                path for path in output_dir.glob(f"*{extension}")
                if path.is_file() and (
                    path not in existing_output_files or
                    (path.stat().st_mtime_ns, path.stat().st_size) != existing_output_files[path]
                )
            ]
            if len(created_files) != 1:
                raise ExportError("DCE가 생성한 내보내기 파일을 하나로 확인할 수 없습니다.")
            final_path = created_files[0]
        if is_markdown:
            if uses_default_markdown_path:
                # Only consider files which appeared during this DCE run.
                # This intentionally avoids using mtime as a proxy for
                # provenance, because user files may have future timestamps.
                json_files = [
                    path for path in output_dir.glob("*.json")
                    if path not in existing_json_paths
                ]
                if len(json_files) != 1:
                    if not json_files:
                        raise ExportError("DCE가 생성한 JSON 내보내기 파일을 찾을 수 없습니다.")
                    raise ExportError(
                        "DCE가 생성한 JSON 내보내기 파일이 여러 개여서 변환할 수 없습니다."
                    )
                json_path = json_files[0]
            else:
                # An explicit path is unambiguous and remains supported even
                # when unrelated JSON files are present beside it.
                json_path = Path(options.output_path)
                if not json_path.is_file():
                    raise ExportError("지정한 JSON 내보내기 파일을 찾을 수 없습니다.")

            md_path = json_path.with_suffix('.md')

            callback(LogEvent(
                level=LogLevel.INFO,
                message=f"Markdown 변환 중: {json_path.name} → {md_path.name}"
            ))

            convert_json_to_markdown(json_path, md_path)

            # This is either the file explicitly requested by the caller or
            # one created during this DCE invocation.
            json_path.unlink()

            final_path = md_path

        callback(LogEvent(
            level=LogLevel.SUCCESS,
            message=f"완료: {final_path}"
        ))

        return final_path

    def _export_default_channel(
        self, options: ExportOptions, callback: LogCallback, streaming: bool,
    ) -> Path:
        """Stage a templated export so an existing destination is never overwritten."""
        output_dir = self._prepare_output_dir(options.output_dir)
        is_markdown = options.export_format == ExportFormat.MARKDOWN
        extension = '.json' if is_markdown else options.export_format.get_extension()

        with tempfile.TemporaryDirectory(prefix='.discord-export-', dir=output_dir) as staging:
            stage_root = Path(staging)
            template = stage_root / '%G' / '%T' / f'%C [%c]{extension}'
            staged_options = replace(options, output_path=template)
            cmd = self._build_command('export', staged_options)
            callback(LogEvent(level=LogLevel.INFO, message=f"채널 내보내기 시작: {options.channel_id}"))

            if streaming:
                return_code = self._run_command_streaming(cmd, callback)
                if self._cancelled:
                    raise ExportCancelled("내보내기가 중지되었습니다.")
                if return_code != 0:
                    raise ExportError(
                        f"내보내기 실패 (종료 코드: {return_code})",
                        code=self._last_error_code,
                    )
            else:
                self._run_command(cmd)

            files = [path for path in stage_root.rglob(f'*{extension}') if path.is_file()]
            if len(files) != 1:
                if is_markdown:
                    detail = ("DCE가 생성한 JSON 내보내기 파일을 찾을 수 없습니다." if not files else
                              "DCE가 생성한 JSON 내보내기 파일이 여러 개여서 변환할 수 없습니다.")
                else:
                    detail = "DCE가 생성한 내보내기 파일을 하나로 확인할 수 없습니다."
                raise ExportError(detail)
            source = files[0]
            if is_markdown:
                markdown_path = source.with_suffix('.md')
                convert_json_to_markdown(source, markdown_path)
                source.unlink()
                source = markdown_path

            relative = source.relative_to(stage_root)
            if options.media:
                # Media URLs are relative to the exported file. Keep the whole
                # bundle together, including assets DCE placed beside it.
                target_root = output_dir
                if any((target_root / path.relative_to(stage_root)).exists()
                       for path in stage_root.rglob('*') if path.is_file()):
                    suffix = 2
                    target_root = output_dir / f'channel-{options.channel_id} ({suffix})'
                    while target_root.exists():
                        suffix += 1
                        target_root = output_dir / f'channel-{options.channel_id} ({suffix})'
                for staged_file in stage_root.rglob('*'):
                    if staged_file.is_file():
                        target = target_root / staged_file.relative_to(stage_root)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with staged_file.open('rb') as reader, target.open('xb') as writer:
                            shutil.copyfileobj(reader, writer)
                destination = target_root / relative
            else:
                destination = output_dir / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                suffix = 2
                while True:
                    created = False
                    try:
                        with source.open('rb') as reader, destination.open('xb') as writer:
                            created = True
                            shutil.copyfileobj(reader, writer)
                        break
                    except FileExistsError:
                        destination = output_dir / relative.with_name(
                            f'{relative.stem} ({suffix}){relative.suffix}'
                        )
                        suffix += 1
                    except Exception:
                        if created:
                            destination.unlink(missing_ok=True)
                        raise

        callback(LogEvent(level=LogLevel.SUCCESS, message=f"완료: {destination}"))
        return destination

    def export_guild(
        self,
        options: ExportOptions,
        log_callback: Optional[LogCallback] = None
    ) -> Path:
        """
        Export all channels in a Discord guild.

        Args:
            options: Export options including guild_id.
            log_callback: Optional callback for streaming logs.
                         If None, uses default print-based callback.

        Returns:
            Path to the output directory.

        Raises:
            ExportError: If export fails.
            ValueError: If guild_id is not provided.
        """
        if not options.guild_id:
            raise ValueError("guild_id is required for guild export")

        # Use default callback if none provided
        callback = log_callback or default_log_callback

        # Validate the parent output_dir BEFORE generate_guild_output_filename
        # (which creates a subdirectory under it). This surfaces permission
        # or missing-parent errors as a friendly ExportError.
        parent_dir = self._prepare_output_dir(options.output_dir)

        # Generate output directory if not specified
        output_dir = generate_guild_output_filename(
            options.guild_id,
            options.export_format,
            parent_dir,
        )

        # DCE does not produce Markdown. Convert every exported JSON afterward.
        extension = '.json' if options.export_format == ExportFormat.MARKDOWN else options.export_format.get_extension()
        options.output_path = output_dir / '%G' / '%T' / f'%C [%c]{extension}'

        callback(LogEvent(
            level=LogLevel.INFO,
            message=f"서버 내보내기 시작: {options.guild_id}"
        ))

        if options.include_threads:
            callback(LogEvent(
                level=LogLevel.INFO,
                message=f"스레드 포함 옵션: {options.include_threads}"
            ))

        cmd = self._build_command('exportguild', options)

        # Use streaming if callback provided, otherwise use blocking
        if log_callback:
            return_code = self._run_command_streaming(cmd, callback)

            # Check if cancelled first (return code -1)
            if self._cancelled:
                callback(LogEvent(
                    level=LogLevel.WARNING,
                    message="내보내기가 중지되었습니다."
                ))
                raise ExportCancelled("내보내기가 중지되었습니다.")

            if return_code != 0:
                raise ExportError(
                    f"내보내기 실패 (종료 코드: {return_code})",
                    code=self._last_error_code,
                )
        else:
            result = self._run_command(cmd)
            # Print output (sanitized)
            token = self._get_token()
            if result.stdout:
                print(sanitize_error_message(result.stdout, token))

        if options.export_format == ExportFormat.MARKDOWN:
            self._convert_directory_to_markdown(output_dir, callback)

        callback(LogEvent(
            level=LogLevel.SUCCESS,
            message=f"완료: {output_dir}"
        ))

        return output_dir

    def export_dm(
        self,
        options: ExportOptions,
        log_callback: Optional[LogCallback] = None,
    ) -> Path:
        """
        Export all DM channels.

        Args:
            options: Export options.
            log_callback: Optional callback for streaming logs. If None,
                          uses default print-based callback (blocking mode).

        Returns:
            Path to the output directory.

        Raises:
            ExportError: If export fails or output_dir is not usable.
        """
        from datetime import datetime

        callback = log_callback or default_log_callback

        # Validate the parent output directory (friendly error if missing /
        # not writable) before creating the timestamped subdirectory.
        parent_dir = self._prepare_output_dir(options.output_dir)

        timestamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        output_dir = parent_dir / f"dm-export-{timestamp}"
        suffix = 2
        while output_dir.exists():
            output_dir = parent_dir / f"dm-export-{timestamp} ({suffix})"
            suffix += 1
        output_dir.mkdir(parents=True)

        extension = '.json' if options.export_format == ExportFormat.MARKDOWN else options.export_format.get_extension()
        options.output_path = output_dir / '%G' / '%T' / f'%C [%c]{extension}'

        callback(LogEvent(
            level=LogLevel.INFO,
            message="DM 내보내기 시작"
        ))

        cmd = self._build_command('exportdm', options)

        # Use streaming if callback provided, otherwise blocking for
        # backward compatibility with existing CLI callers.
        if log_callback:
            return_code = self._run_command_streaming(cmd, callback)

            if self._cancelled:
                callback(LogEvent(
                    level=LogLevel.WARNING,
                    message="내보내기가 중지되었습니다."
                ))
                raise ExportCancelled("내보내기가 중지되었습니다.")

            if return_code != 0:
                raise ExportError(
                    f"내보내기 실패 (종료 코드: {return_code})",
                    code=self._last_error_code,
                )
        else:
            result = self._run_command(cmd)
            token = self._get_token()
            if result.stdout:
                print(sanitize_error_message(result.stdout, token))

        if options.export_format == ExportFormat.MARKDOWN:
            self._convert_directory_to_markdown(output_dir, callback)

        callback(LogEvent(
            level=LogLevel.SUCCESS,
            message=f"완료: {output_dir}"
        ))
        return output_dir

    @staticmethod
    def _convert_directory_to_markdown(output_dir: Path, callback: LogCallback) -> None:
        json_paths = sorted(output_dir.rglob('*.json'))
        if not json_paths:
            raise ExportError("DCE가 생성한 JSON 내보내기 파일을 찾을 수 없습니다.")
        for json_path in json_paths:
            md_path = json_path.with_suffix('.md')
            convert_json_to_markdown(json_path, md_path)
            json_path.unlink()
            callback(LogEvent(level=LogLevel.INFO, message=f"Markdown 변환 완료: {md_path}"))

    def list_guilds(self) -> str:
        """
        List all accessible guilds.

        Returns:
            The command output with guild list.
        """
        dce_path = self._get_dce_path()
        token = self._get_token()

        cmd = [dce_path, 'guilds']
        if self.token_type == 'bot':
            cmd.append('--bot')
        result = self._run_command(cmd)

        return sanitize_error_message(result.stdout, token)

    def list_channels(self, guild_id: str, include_threads: str = "None",
                      include_vc: bool = True) -> str:
        """
        List all channels in a guild.

        Args:
            guild_id: The guild ID.
            include_threads: Thread inclusion mode ("None", "Active", "All").
            include_vc: Include voice channels. Default True.

        Returns:
            The command output with channel list.
        """
        dce_path = self._get_dce_path()
        token = self._get_token()

        cmd = [dce_path, 'channels', '-g', guild_id,
               '--include-threads', include_threads,
               '--include-vc', str(include_vc)]
        if self.token_type == 'bot':
            cmd.append('--bot')
        result = self._run_command(cmd)

        return sanitize_error_message(result.stdout, token)

    def list_dm_channels(self) -> str:
        """
        List all DM channels.

        Returns:
            The command output with DM channel list.
        """
        dce_path = self._get_dce_path()
        token = self._get_token()

        cmd = [dce_path, 'dm']
        if self.token_type == 'bot':
            cmd.append('--bot')
        result = self._run_command(cmd)

        return sanitize_error_message(result.stdout, token)
