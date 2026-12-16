"""Standalone DCE preparation without network access or real credentials."""

import hashlib
import io
import os
import platform
import zipfile

import pytest

from discord_exporter import dce_install
from discord_exporter.config import ConfigManager
from discord_exporter.dce_install import asset_name, install_latest


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("Windows", "AMD64", "win-x64"),
        ("Darwin", "arm64", "osx-arm64"),
        ("Darwin", "x86_64", "osx-x64"),
    ],
)
def test_asset_name_matches_platform(monkeypatch, system, machine, expected):
    monkeypatch.setattr(platform, "system", lambda: system)
    monkeypatch.setattr(platform, "machine", lambda: machine)
    assert asset_name() == f"DiscordChatExporter.Cli.{expected}.zip"


def test_first_run_installs_and_reuses_dce(isolated_home, monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    name = asset_name()
    url = f"https://github.com/Tyrrrz/DiscordChatExporter/releases/download/2.48/{name}"
    archive_bytes = io.BytesIO()
    with zipfile.ZipFile(archive_bytes, "w") as archive:
        executable = "DiscordChatExporter.Cli.exe" if os.name == "nt" else "DiscordChatExporter.Cli"
        archive.writestr(executable, "fake executable")
        archive.writestr("companion.dat", "required companion")
    monkeypatch.setitem(dce_install.ARCHIVE_SHA256, name,
                        hashlib.sha256(archive_bytes.getvalue()).hexdigest())

    calls = []

    def fake_urlopen(request, timeout, context):
        assert context.verify_mode != 0
        calls.append(request.full_url)
        response = io.BytesIO(archive_bytes.getvalue())
        response.headers = {}
        return response

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    config = ConfigManager()
    executable = install_latest(config)
    assert config.get_dce_path() == executable
    assert (isolated_home / ".discord-exporter/dce/2.48/DiscordChatExporter.Cli.osx-arm64/companion.dat").is_file()
    assert install_latest(config) == executable
    assert calls == [url]


def test_rejects_archive_path_traversal(isolated_home, monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    name = asset_name()
    archive_bytes = io.BytesIO()
    with zipfile.ZipFile(archive_bytes, "w") as archive:
        archive.writestr("../outside", "no")
    monkeypatch.setitem(dce_install.ARCHIVE_SHA256, name,
                        hashlib.sha256(archive_bytes.getvalue()).hexdigest())
    def fake_urlopen(request, timeout, context):
        response = io.BytesIO(archive_bytes.getvalue())
        response.headers = {}
        return response

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    with pytest.raises(RuntimeError, match="허용되지 않은 경로"):
        install_latest(ConfigManager())
    assert not (isolated_home / ".discord-exporter/outside").exists()


def test_rejects_archive_with_wrong_sha256(isolated_home, monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: _archive_response())

    with pytest.raises(RuntimeError, match="SHA-256"):
        install_latest(ConfigManager())
    assert not (isolated_home / ".discord-exporter/dce/2.48").exists()


def _archive_response():
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr("DiscordChatExporter.Cli", "tampered")
    response = io.BytesIO(archive.getvalue())
    response.headers = {}
    return response
