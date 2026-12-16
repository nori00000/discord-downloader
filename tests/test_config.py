"""
Tests for discord_exporter.config.ConfigManager.

Focus: permission hardening (chmod 600), env var precedence, round-trip
persistence, and the auto-migration of legacy world-readable config files.
"""

import json
import os
import stat

import keyring
import pytest

from discord_exporter.config import ConfigManager

pytestmark = pytest.mark.usefixtures("isolated_home")


# ---------------------------------------------------------------------------
# Permission hardening
# ---------------------------------------------------------------------------

@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions don't apply on Windows")
def test_save_token_sets_mode_0600(isolated_home):
    cm = ConfigManager()
    cm.set_token("Njk4OTIyMDU1MzQ5MDQzMzEx.fake.token_value_for_test_only")

    cfg_path = isolated_home / ".discord-exporter" / "config.json"
    env_path = isolated_home / ".discord-exporter" / ".env"

    for path in (cfg_path, env_path):
        assert path.exists(), f"{path} not created"
        mode = stat.S_IMODE(path.stat().st_mode)
        assert mode == 0o600, f"{path} has mode {oct(mode)}, expected 0o600"
        assert "token_value_for_test_only" not in path.read_text()


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions don't apply on Windows")
def test_load_migrates_legacy_0644_config(isolated_home):
    """Legacy config files written with world-readable perms must be
    re-chmod'd to 0600 at load time so users don't stay exposed."""
    cfg_dir = isolated_home / ".discord-exporter"
    cfg_dir.mkdir()
    cfg_path = cfg_dir / "config.json"
    cfg_path.write_text(json.dumps({"token": "fake_legacy_token"}))
    os.chmod(cfg_path, 0o644)

    # Instantiating ConfigManager loads + migrates
    ConfigManager()

    mode = stat.S_IMODE(cfg_path.stat().st_mode)
    assert mode == 0o600, f"legacy config still {oct(mode)}"


# ---------------------------------------------------------------------------
# Round-trip persistence
# ---------------------------------------------------------------------------

def test_set_and_get_token_roundtrip():
    cm = ConfigManager()
    assert cm.get_token() is None

    cm.set_token("abc123")

    # New instance should read the value back from disk
    cm2 = ConfigManager()
    assert cm2.get_token() == "abc123"


def test_env_var_overrides_config(monkeypatch):
    cm = ConfigManager()
    cm.set_token("from_config")

    monkeypatch.setenv("DISCORD_TOKEN", "from_env")
    cm2 = ConfigManager()
    assert cm2.get_token() == "from_env", "env var must take precedence"


def test_multiple_accounts_are_selected_without_plaintext_config(isolated_home):
    cm = ConfigManager()
    cm.set_token("first-synthetic-token")
    cm.set_account_token("second", "second-synthetic-token")
    assert cm.list_accounts() == ["default", "second"]
    cm.set_active_account("second")
    assert cm.get_token() == "second-synthetic-token"
    assert ConfigManager().get_token() == "second-synthetic-token"
    content = (isolated_home / ".discord-exporter/config.json").read_text()
    assert "first-synthetic-token" not in content
    assert "second-synthetic-token" not in content


def test_legacy_plaintext_token_migrates_to_keychain(isolated_home):
    path = isolated_home / ".discord-exporter/config.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"token": "legacy-synthetic-token"}))
    cm = ConfigManager()
    assert cm.get_token() == "legacy-synthetic-token"
    assert "legacy-synthetic-token" not in path.read_text()
    assert "legacy-synthetic-token" not in (path.parent / ".env").read_text()


def test_keychain_failure_never_writes_token_to_config(isolated_home, monkeypatch):
    def fail(*args):
        raise RuntimeError('backend unavailable')

    monkeypatch.setattr(keyring, 'set_password', fail)
    cm = ConfigManager()
    with pytest.raises(RuntimeError, match='키체인'):
        cm.set_token('synthetic-token')
    path = isolated_home / '.discord-exporter/config.json'
    assert not path.exists() or 'synthetic-token' not in path.read_text()


def test_bot_account_type_persists_without_secret_in_config(isolated_home):
    manager = ConfigManager()
    manager.set_account_token('archivebot', 'synthetic-bot-token', 'bot')
    manager.set_active_account('archivebot')
    reopened = ConfigManager()
    assert reopened.get_token_type() == 'bot'
    assert reopened.get_token() == 'synthetic-bot-token'
    config_text = (isolated_home / '.discord-exporter/config.json').read_text()
    assert 'synthetic-bot-token' not in config_text


# ---------------------------------------------------------------------------
# Token masking
# ---------------------------------------------------------------------------

def test_mask_token_short_input():
    cm = ConfigManager()
    assert cm.mask_token("") == "****"
    assert cm.mask_token("short") == "****"


def test_mask_token_shows_only_edges():
    cm = ConfigManager()
    token = "XXX1XXX2XXX3XXX4XXX5XXX6.FAKE.abcdefGHIJK"
    masked = cm.mask_token(token)
    assert masked == "XXX1...HIJK"
    # Middle section must never leak
    assert "FAKE" not in masked
    assert token not in masked
