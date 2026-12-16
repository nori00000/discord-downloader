"""Standalone DCE preparation without network access or real credentials."""

import io
import json
import os
import platform
import zipfile

import pytest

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
    release = {"tag_name": "2.48", "assets": [{"name": name, "browser_download_url": url}]}
    archive_bytes = io.BytesIO()
    with zipfile.ZipFile(archive_bytes, "w") as archive:
        executable = "DiscordChatExporter.Cli.exe" if os.name == "nt" else "DiscordChatExporter.Cli"
        archive.writestr(executable, "fake executable")
        archive.writestr("companion.dat", "required companion")

    calls = []

    def fake_urlopen(request, timeout, context):
        assert context.verify_mode != 0
        calls.append(request.full_url)
        data = json.dumps(release).encode() if len(calls) == 1 else archive_bytes.getvalue()
        response = io.BytesIO(data)
        response.headers = {}
        return response

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    config = ConfigManager()
    executable = install_latest(config)
    assert config.get_dce_path() == executable
    assert (isolated_home / ".discord-exporter/dce/2.48/DiscordChatExporter.Cli.osx-arm64/companion.dat").is_file()
    assert install_latest(config) == executable
    assert calls == ["https://api.github.com/repos/Tyrrrz/DiscordChatExporter/releases/latest", url]


def test_rejects_archive_path_traversal(isolated_home, monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    name = asset_name()
    url = f"https://github.com/Tyrrrz/DiscordChatExporter/releases/download/2.48/{name}"
    release = {"tag_name": "2.48", "assets": [{"name": name, "browser_download_url": url}]}
    archive_bytes = io.BytesIO()
    with zipfile.ZipFile(archive_bytes, "w") as archive:
        archive.writestr("../outside", "no")
    responses = iter([json.dumps(release).encode(), archive_bytes.getvalue()])
    def fake_urlopen(request, timeout, context):
        response = io.BytesIO(next(responses))
        response.headers = {}
        return response

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    with pytest.raises(RuntimeError, match="허용되지 않은 경로"):
        install_latest(ConfigManager())
    assert not (isolated_home / ".discord-exporter/outside").exists()
