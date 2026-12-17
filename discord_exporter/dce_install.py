"""Install the matching DiscordChatExporter CLI for a standalone GUI."""

import hashlib
import os
import platform
import shutil
import ssl
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import certifi

DCE_VERSION = "2.48"
RELEASE_BASE = f"https://github.com/Tyrrrz/DiscordChatExporter/releases/download/{DCE_VERSION}"
ARCHIVE_SHA256 = {
    "DiscordChatExporter.Cli.win-x64.zip": "9f6706f6311f1387bc29d536e951d6c758716a57f59a2f2ce1718616ea6574b1",
    "DiscordChatExporter.Cli.osx-arm64.zip": "623f9d2dce568e17a46b8fbd366a18dca49803d386216f4ba24507d2c000fee9",
    "DiscordChatExporter.Cli.osx-x64.zip": "91b4eae3525df85d084969004f3a287edad4eeaafd664e4869b26bb8422e2e88",
}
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
    """Install the audited DCE release, verifying its archive before extraction."""
    existing = config.get_dce_path()
    if existing:
        return existing

    name = asset_name()
    url = f"{RELEASE_BASE}/{name}"
    tls_context = ssl.create_default_context(cafile=certifi.where())

    config_dir = config.get_config_path()
    config_dir.mkdir(parents=True, exist_ok=True)
    target_dir = config_dir / "dce" / DCE_VERSION / name.removesuffix(".zip")
    executable = target_dir / ("DiscordChatExporter.Cli.exe" if os.name == "nt" else "DiscordChatExporter.Cli")
    if executable.is_file():
        config.set_dce_path(str(executable))
        return str(executable)

    with tempfile.TemporaryDirectory(dir=config_dir) as temporary:
        archive_path = Path(temporary) / name
        digest = hashlib.sha256()
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "discord-downloader"}), timeout=60, context=tls_context) as response, archive_path.open("wb") as output:
            if int(response.headers.get("Content-Length", "0")) > MAX_ARCHIVE_BYTES:
                raise RuntimeError("DCE 압축 파일 크기가 허용 범위를 넘었습니다.")
            copied = 0
            while chunk := response.read(1024 * 1024):
                copied += len(chunk)
                if copied > MAX_ARCHIVE_BYTES:
                    raise RuntimeError("DCE 압축 파일 크기가 허용 범위를 넘었습니다.")
                digest.update(chunk)
                output.write(chunk)

        if digest.hexdigest() != ARCHIVE_SHA256[name]:
            raise RuntimeError("DCE 압축 파일 SHA-256 검증에 실패했습니다.")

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
