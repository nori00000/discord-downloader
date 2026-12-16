"""Structured error classification must not inspect incidental digits."""

import subprocess

import pytest

from discord_exporter.core.errors import ErrorCode, classify_dce_error
from discord_exporter.exporter import Exporter, ExportError
from discord_exporter.utils import parse_dce_error


def test_http_auth_code_and_export_error_code():
    assert classify_dce_error('Request failed with HTTP 401 Unauthorized') == ErrorCode.AUTH
    assert ExportError('auth', code=ErrorCode.AUTH).code == ErrorCode.AUTH


def test_channel_name_with_1500_is_not_server_error():
    assert classify_dce_error('Exporting channel project-1500') == ErrorCode.UNKNOWN
    assert parse_dce_error('Exporting channel project-1500')[0] == 'unknown'


def test_http_status_500_is_dce_error():
    assert classify_dce_error('response status code: 500') == ErrorCode.DCE


def test_blocking_dce_failure_preserves_auth_code(fake_dce, monkeypatch, isolated_home):
    from discord_exporter.config import ConfigManager

    config = ConfigManager()
    config.set_token('synthetic_token_for_test')
    config.set_dce_path(str(fake_dce))
    exporter = Exporter(config)

    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout='', stderr='HTTP 401 Unauthorized')

    monkeypatch.setattr(subprocess, 'run', fake_run)
    with pytest.raises(ExportError) as failure:
        exporter._run_command([str(fake_dce), 'guilds'])
    assert failure.value.code == ErrorCode.AUTH
