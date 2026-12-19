from pathlib import Path

import pytest

from guild.core import paths

ROOT = Path(__file__).resolve().parent.parent

@pytest.fixture
def xdg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    return tmp_path

def test_directories_follow_the_xdg_variables(xdg):
    assert paths.data_dir() == xdg / "data" / "guild"
    assert paths.config_dir() == xdg / "config" / "guild"
    assert paths.cache_dir() == xdg / "cache" / "guild"

def test_database_and_profile_paths_live_under_data_and_cache(xdg):
    assert paths.database_path() == xdg / "data" / "guild" / "guild.db"
    assert paths.profile_storage_dir() == xdg / "data" / "guild" / "profile"
    assert paths.profile_cache_dir() == xdg / "cache" / "guild" / "http"

def test_ensure_dirs_creates_everything_and_can_run_twice(xdg):
    assert not (xdg / "data").exists()
    paths.ensure_dirs()
    paths.ensure_dirs()
    for directory in (
        paths.data_dir(),
        paths.config_dir(),
        paths.cache_dir(),
        paths.profile_storage_dir(),
        paths.profile_cache_dir(),
    ):
        assert directory.is_dir()
    assert not paths.database_path().exists()

def test_nothing_points_inside_the_source_tree(xdg):
    for directory in (paths.data_dir(), paths.config_dir(), paths.cache_dir(), paths.database_path()):
        assert ROOT not in directory.parents
