"""
Tests for discord_exporter.exporter - command building, token masking in
logs, output dir validation, and error paths.

We DO NOT invoke real DCE. Instead we stub ConfigManager to return a token
and a path to a fake DCE script created by the `fake_dce` fixture.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from discord_exporter.config import ConfigManager
from discord_exporter.exporter import (
    DCENotFoundError,
    Exporter,
    ExportError,
    ExportOptions,
    TokenNotConfiguredError,
)
from discord_exporter.utils import ExportFormat

pytestmark = pytest.mark.usefixtures("isolated_home")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_exporter(fake_dce: Path, token: str = "t.E.st") -> Exporter:
    cm = ConfigManager()
    cm.set_token(token)
    cm.set_dce_path(str(fake_dce))
    return Exporter(cm)


# ---------------------------------------------------------------------------
# Command building
# ---------------------------------------------------------------------------

class TestBuildCommand:
    def test_bot_account_marks_dce_command_without_token_argv(self, fake_dce):
        config = ConfigManager()
        config.set_account_token('archivebot', 'synthetic-bot-token', 'bot')
        config.set_active_account('archivebot')
        config.set_dce_path(str(fake_dce))
        exporter = Exporter(config)
        command = exporter._build_command('export', ExportOptions(channel_id='123'))
        assert '--bot' in command
        assert 'synthetic-bot-token' not in command
        assert exporter._process_options()['env']['DISCORD_TOKEN'] == 'synthetic-bot-token'

    def test_channel_export_includes_required_flags(self, fake_dce):
        ex = _make_exporter(fake_dce)
        opts = ExportOptions(
            channel_id="123456789012345678",
            export_format=ExportFormat.HTML_DARK,
        )
        cmd = ex._build_command("export", opts)
        assert cmd[0] == str(fake_dce)
        assert cmd[1] == "export"
        assert "-t" not in cmd
        assert "-c" in cmd
        assert "123456789012345678" in cmd
        assert "-f" in cmd
        assert "HtmlDark" in cmd

    def test_markdown_format_uses_json_backend(self, fake_dce):
        ex = _make_exporter(fake_dce)
        opts = ExportOptions(
            channel_id="100",
            export_format=ExportFormat.MARKDOWN,
        )
        cmd = ex._build_command("export", opts)
        # Markdown is synthesized from a JSON export
        assert "Json" in cmd
        assert "Markdown" not in cmd

    def test_date_range_and_media_flags(self, fake_dce):
        ex = _make_exporter(fake_dce)
        opts = ExportOptions(
            channel_id="100",
            after="2024-01-01 00:00:00",
            before="2024-12-31 00:00:00",
            media=True,
            include_threads="all",
        )
        cmd = ex._build_command("export", opts)
        assert "--after" in cmd and "2024-01-01 00:00:00" in cmd
        assert "--before" in cmd and "2024-12-31 00:00:00" in cmd
        assert "--media" in cmd
        assert "--include-threads" in cmd and "all" in cmd

    def test_default_parallel_setting_is_left_to_dce(self, fake_dce):
        ex = _make_exporter(fake_dce)
        opts = ExportOptions(channel_id="100")
        cmd = ex._build_command("export", opts)
        assert "--parallel" not in cmd


# ---------------------------------------------------------------------------
# Token masking in display command
# ---------------------------------------------------------------------------

class TestDisplayCommand:
    def test_build_display_command_masks_token(self, fake_dce):
        token = "Njk4OTIyMDU1MzQ5MDQzMzEx.fake.value_under_test"
        ex = _make_exporter(fake_dce, token=token)
        cmd = ex._build_command(
            "export",
            ExportOptions(channel_id="100", export_format=ExportFormat.JSON),
        )
        display = ex._build_display_command(cmd)
        assert token not in display
        assert "-t" not in display
        # Other args still visible
        assert "100" in display
        assert "Json" in display


def test_dce_token_is_passed_only_by_environment(fake_dce, monkeypatch):
    ex = _make_exporter(fake_dce, token="synthetic_token_for_test")
    captured = {}

    def fake_run(cmd, **kwargs):
        captured.update(cmd=cmd, **kwargs)
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    assert ex.list_guilds() == "ok"
    assert "synthetic_token_for_test" not in captured["cmd"]
    assert "-t" not in captured["cmd"]
    assert captured["env"]["DISCORD_TOKEN"] == "synthetic_token_for_test"
    assert captured["creationflags"] == 0x08000000


@pytest.mark.parametrize("operation", ["guild", "dm"])
def test_multi_channel_markdown_converts_every_json(tmp_path, monkeypatch, operation):
    ex = _make_exporter(Path(sys.executable))
    seen = {}

    def fake_run(cmd):
        output = Path(cmd[cmd.index("-o") + 1])
        assert output.suffix == ".json"
        seen["output"] = output
        for relative in ("first.json", "category/second.json"):
            artifact = output.parents[2] / "Server" / "Category" / relative
            artifact.parent.mkdir(parents=True, exist_ok=True)
            artifact.write_text('{"guild":{"name":"Test"},"channel":{"name":"general"},"messages":[]}', encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(ex, "_run_command", fake_run)
    options = ExportOptions(guild_id="100" if operation == "guild" else None,
                            export_format=ExportFormat.MARKDOWN, output_dir=tmp_path)
    result = ex.export_guild(options) if operation == "guild" else ex.export_dm(options)
    assert seen["output"].parents[2] == result
    assert len(list(result.rglob("*.md"))) == 2
    assert not list(result.rglob("*.json"))


# ---------------------------------------------------------------------------
# _prepare_output_dir
# ---------------------------------------------------------------------------

class TestPrepareOutputDir:
    def test_none_returns_cwd(self, fake_dce):
        ex = _make_exporter(fake_dce)
        result = ex._prepare_output_dir(None)
        assert result == Path.cwd()

    def test_creates_missing_dir(self, fake_dce, tmp_path):
        ex = _make_exporter(fake_dce)
        target = tmp_path / "new_output"
        ex._prepare_output_dir(target)
        assert target.exists()

    def test_existing_dir(self, fake_dce, tmp_path):
        ex = _make_exporter(fake_dce)
        result = ex._prepare_output_dir(tmp_path)
        assert result == tmp_path.expanduser()

    def test_file_as_dir_raises(self, fake_dce, tmp_path):
        ex = _make_exporter(fake_dce)
        f = tmp_path / "file.txt"
        f.write_text("hi")
        with pytest.raises(ExportError):
            ex._prepare_output_dir(f)


# ---------------------------------------------------------------------------
# Configuration guards
# ---------------------------------------------------------------------------

class TestConfigurationGuards:
    def test_missing_token_raises(self, isolated_home, fake_dce):
        cm = ConfigManager()
        cm.set_dce_path(str(fake_dce))
        ex = Exporter(cm)
        with pytest.raises(TokenNotConfiguredError):
            ex._get_token()

    def test_missing_dce_raises(self, isolated_home):
        cm = ConfigManager()
        cm.set_token("t.E.st")
        ex = Exporter(cm)
        with pytest.raises(DCENotFoundError):
            ex._get_dce_path()

    @pytest.mark.skipif(
        os.name == "nt",
        reason="Windows has no POSIX +x bit; os.access(..., X_OK) returns True "
               "for any regular file so this guard only fires on POSIX.",
    )
    def test_non_executable_dce_raises(self, isolated_home, tmp_path):
        dce = tmp_path / "not_executable"
        dce.write_text("x")
        # No chmod +x
        cm = ConfigManager()
        cm.set_token("t.E.st")
        cm.set_dce_path(str(dce))
        ex = Exporter(cm)
        with pytest.raises(DCENotFoundError) as exc_info:
            ex._get_dce_path()
        assert "실행 권한" in str(exc_info.value)


# ---------------------------------------------------------------------------
# export_channel signature — no real subprocess, just exercise argument paths
# ---------------------------------------------------------------------------

class TestExportChannelRequiresChannelId:
    def test_missing_channel_id_raises(self, fake_dce):
        ex = _make_exporter(fake_dce)
        with pytest.raises(ValueError):
            ex.export_channel(ExportOptions())


def test_default_html_returns_actual_dce_filename(tmp_path, monkeypatch):
    """A %C template must never be reported as the saved file."""
    runner = tmp_path / "fake_dce.py"
    runner.write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "template = Path(sys.argv[sys.argv.index('-o') + 1])\n"
        "artifact = template.parents[2] / 'Server' / 'Category' / 'general [123].html'\n"
        "artifact.parent.mkdir(parents=True, exist_ok=True)\n"
        "artifact.write_text('exported')\n"
    )
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    (output_dir / "old.html").write_text("do not select")
    ex = _make_exporter(Path(sys.executable))
    build_command = ex._build_command

    def build_runner_command(subcommand, options):
        return [str(Path(sys.executable)), str(runner), *build_command(subcommand, options)[1:]]

    monkeypatch.setattr(ex, "_build_command", build_runner_command)
    result = ex.export_channel(ExportOptions(
        channel_id="123456789012345678", export_format=ExportFormat.HTML_DARK,
        output_dir=output_dir,
    ))
    assert result == output_dir / "Server" / "Category" / "general [123].html"


def test_repeated_channel_export_adds_suffix_without_overwrite(tmp_path, monkeypatch):
    ex = _make_exporter(Path(sys.executable))

    def fake_run(cmd):
        template = Path(cmd[cmd.index('-o') + 1])
        artifact = template.parents[2] / 'Server' / 'Category' / 'general [123].html'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('new export', encoding='utf-8')
        return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')

    monkeypatch.setattr(ex, '_run_command', fake_run)
    original = tmp_path / 'Server' / 'Category' / 'general [123].html'
    original.parent.mkdir(parents=True)
    original.write_text('old export', encoding='utf-8')
    result = ex.export_channel(ExportOptions(channel_id='123', output_dir=tmp_path))
    assert result == original.with_name('general [123] (2).html')
    assert original.read_text(encoding='utf-8') == 'old export'
    assert result.read_text(encoding='utf-8') == 'new export'


def test_media_bundle_is_preserved_when_channel_name_collides(tmp_path, monkeypatch):
    ex = _make_exporter(Path(sys.executable))

    def fake_run(cmd):
        template = Path(cmd[cmd.index('-o') + 1])
        base = template.parents[2] / 'Server' / 'Category'
        base.mkdir(parents=True)
        (base / 'general [123].html').write_text('new export')
        assets = base / 'general [123]_Files'
        assets.mkdir()
        (assets / 'image.png').write_bytes(b'picture')
        return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')

    monkeypatch.setattr(ex, '_run_command', fake_run)
    previous = tmp_path / 'Server' / 'Category' / 'general [123].html'
    previous.parent.mkdir(parents=True)
    previous.write_text('old export')
    result = ex.export_channel(ExportOptions(channel_id='123', output_dir=tmp_path, media=True))
    assert result != previous
    assert previous.read_text() == 'old export'
    assert (result.parent / 'general [123]_Files' / 'image.png').read_bytes() == b'picture'


class TestExportChannelMarkdown:
    def test_default_output_ignores_preexisting_future_json(self, tmp_path, monkeypatch):
        """Only convert and delete the JSON artifact created by this DCE run."""
        runner = tmp_path / "fake_dce.py"
        runner.write_text(
            "import sys\n"
            "from pathlib import Path\n"
            "output_path = Path(sys.argv[sys.argv.index('-o') + 1])\n"
            "output_path = output_path.parents[2] / 'Server' / 'Category' / 'dce-output.json'\n"
            "output_path.parent.mkdir(parents=True, exist_ok=True)\n"
            "output_path.write_text(\n"
            "'{\"guild\": {\"name\": \"Test\"}, \"channel\": {\"name\": \"general\"}, \"messages\": []}', "
            "encoding='utf-8')\n"
        )
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        future_json = output_dir / "keep-me.json"
        future_json.write_text('{"do": "not touch"}', encoding="utf-8")
        future_timestamp = 4_102_444_800  # 2100-01-01 UTC
        os.utime(future_json, (future_timestamp, future_timestamp))

        ex = _make_exporter(Path(sys.executable))
        build_command = ex._build_command

        def build_runner_command(subcommand, options):
            return [str(Path(sys.executable)), str(runner), *build_command(subcommand, options)[1:]]

        monkeypatch.setattr(ex, "_build_command", build_runner_command)

        result = ex.export_channel(
            ExportOptions(
                channel_id="123456789012345678",
                export_format=ExportFormat.MARKDOWN,
                output_dir=output_dir,
            )
        )

        assert result == output_dir / "Server" / "Category" / "dce-output.md"
        assert result.read_text(encoding="utf-8").startswith("# general")
        assert not (output_dir / "dce-output.json").exists()
        assert future_json.read_text(encoding="utf-8") == '{"do": "not touch"}'
        assert future_json.stat().st_mtime == future_timestamp

    def test_default_output_raises_when_dce_creates_no_json(self, tmp_path, monkeypatch):
        runner = tmp_path / "fake_dce.py"
        runner.write_text("# Pretend DCE succeeded without creating an output.\n")
        ex = _make_exporter(Path(sys.executable))
        build_command = ex._build_command

        def build_runner_command(subcommand, options):
            return [str(Path(sys.executable)), str(runner), *build_command(subcommand, options)[1:]]

        monkeypatch.setattr(ex, "_build_command", build_runner_command)

        with pytest.raises(ExportError, match="생성한 JSON 내보내기 파일을 찾을 수 없습니다"):
            ex.export_channel(
                ExportOptions(
                    channel_id="123456789012345678",
                    export_format=ExportFormat.MARKDOWN,
                    output_dir=tmp_path / "output",
                )
            )

    def test_default_output_raises_when_dce_creates_multiple_json_files(self, tmp_path, monkeypatch):
        runner = tmp_path / "fake_dce.py"
        runner.write_text(
            "import sys\n"
            "from pathlib import Path\n"
            "output_path = Path(sys.argv[sys.argv.index('-o') + 1])\n"
            "for name in ('first.json', 'second.json'):\n"
            "    (output_path.parents[2] / name).write_text('{}', encoding='utf-8')\n"
        )
        output_dir = tmp_path / "output"
        ex = _make_exporter(Path(sys.executable))
        build_command = ex._build_command

        def build_runner_command(subcommand, options):
            return [str(Path(sys.executable)), str(runner), *build_command(subcommand, options)[1:]]

        monkeypatch.setattr(ex, "_build_command", build_runner_command)

        with pytest.raises(ExportError, match="여러 개여서 변환할 수 없습니다"):
            ex.export_channel(
                ExportOptions(
                    channel_id="123456789012345678",
                    export_format=ExportFormat.MARKDOWN,
                    output_dir=output_dir,
                )
            )
        assert not (output_dir / "first.json").exists()
        assert not (output_dir / "second.json").exists()

    def test_explicit_json_output_is_converted_to_markdown(self, tmp_path, monkeypatch):
        runner = tmp_path / "fake_dce.py"
        runner.write_text(
            "import sys\n"
            "from pathlib import Path\n"
            "output_path = Path(sys.argv[sys.argv.index('-o') + 1])\n"
            "output_path.write_text("
            "'{\"guild\": {\"name\": \"Test\"}, \"channel\": {\"name\": \"general\"}, \"messages\": []}', "
            "encoding='utf-8')\n"
        )
        ex = _make_exporter(Path(sys.executable))
        build_command = ex._build_command

        def build_runner_command(subcommand, options):
            return [str(Path(sys.executable)), str(runner), *build_command(subcommand, options)[1:]]

        monkeypatch.setattr(ex, "_build_command", build_runner_command)
        json_path = tmp_path / "new-output" / "explicit.json"
        json_path.parent.mkdir()
        unrelated_json = json_path.parent / "unrelated.json"
        unrelated_json.write_text('{"do": "not touch"}', encoding="utf-8")

        result = ex.export_channel(
            ExportOptions(
                channel_id="123456789012345678",
                export_format=ExportFormat.MARKDOWN,
                output_path=json_path,
            )
        )

        assert result == json_path.with_suffix(".md")
        assert json_path.parent.is_dir()
        assert result.read_text(encoding="utf-8").startswith("# general")
        assert not json_path.exists()
        assert unrelated_json.read_text(encoding="utf-8") == '{"do": "not touch"}'


class TestExportGuildRequiresGuildId:
    def test_missing_guild_id_raises(self, fake_dce):
        ex = _make_exporter(fake_dce)
        with pytest.raises(ValueError):
            ex.export_guild(ExportOptions())
