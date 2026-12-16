"""Install the matching DiscordChatExporter CLI for a standalone GUI."""

import json
import os
import platform
import shutil
import ssl
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import certifi

RELEASE_API = "https://api.github.com/repos/Tyrrrz/DiscordChatExporter/releases/latest"
MAX_ARCHIVE_BYTES = 250 * 1024 * 1024


def asset_name() -> str:
    system = platform.system()
    machine = platform.machine().lower()
    if system == "Windows" and machine in ("amd64", "x86_64"):
        target = "win-x64"
    elif system == "Darwin" and machine in ("arm64", "aarch64"):
        target = "osx-arm64"
    elif system == "Darwin" and machine in ("x86_64", "amd64"):
        target = "osx-x64"
    else:
        raise RuntimeError(f"지원하지 않는 운영체제/CPU: {system} {machine}")
    return f"DiscordChatExporter.Cli.{target}.zip"


def install_latest(config) -> str:
    """Download once into the user's config directory, then save its executable path."""
    existing = config.get_dce_path()
    if existing:
        return existing

    name = asset_name()
    request = urllib.request.Request(RELEASE_API, headers={"User-Agent": "discord-downloader"})
    tls_context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(request, timeout=30, context=tls_context) as response:
        release = json.load(response)
    asset = next((item for item in release["assets"] if item["name"] == name), None)
    if asset is None:
        raise RuntimeError(f"최신 DCE 릴리스에 {name} 파일이 없습니다.")
    url = asset["browser_download_url"]
    if not url.startswith("https://github.com/Tyrrrz/DiscordChatExporter/releases/download/"):
        raise RuntimeError("DCE 다운로드 주소가 예상한 GitHub 릴리스 주소가 아닙니다.")

    config_dir = config.get_config_path()
    config_dir.mkdir(parents=True, exist_ok=True)
    target_dir = config_dir / "dce" / release["tag_name"] / name.removesuffix(".zip")
    executable = target_dir / ("DiscordChatExporter.Cli.exe" if os.name == "nt" else "DiscordChatExporter.Cli")
    if executable.is_file():
        config.set_dce_path(str(executable))
        return str(executable)

    with tempfile.TemporaryDirectory(dir=config_dir) as temporary:
        archive_path = Path(temporary) / name
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "discord-downloader"}), timeout=60, context=tls_context) as response, archive_path.open("wb") as output:
            if int(response.headers.get("Content-Length", "0")) > MAX_ARCHIVE_BYTES:
                raise RuntimeError("DCE 압축 파일 크기가 허용 범위를 넘었습니다.")
            copied = 0
            while chunk := response.read(1024 * 1024):
                copied += len(chunk)
                if copied > MAX_ARCHIVE_BYTES:
                    raise RuntimeError("DCE 압축 파일 크기가 허용 범위를 넘었습니다.")
                output.write(chunk)

        extracted = Path(temporary) / "extracted"
        extracted.mkdir()
        with zipfile.ZipFile(archive_path) as archive:
            for member in archive.infolist():
                path = Path(member.filename)
                if path.is_absolute() or ".." in path.parts or member.file_size > MAX_ARCHIVE_BYTES:
                    raise RuntimeError("DCE 압축 파일에 허용되지 않은 경로가 있습니다.")
            archive.extractall(extracted)
        candidate = extracted / executable.name
        if not candidate.is_file():
            raise RuntimeError("DCE 압축 파일에서 실행 파일을 찾지 못했습니다.")
        if os.name != "nt":
            candidate.chmod(candidate.stat().st_mode | 0o111)
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(extracted), str(target_dir))

    config.set_dce_path(str(executable))
    return str(executable)
