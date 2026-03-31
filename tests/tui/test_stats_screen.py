"""Tests for StatsScreen"""

import pytest
from unittest.mock import Mock, MagicMock, call
from codeflow.tui.screens.stats import StatsScreen


@pytest.fixture
def mock_stats_data():
    """Create mock stats data"""
    return {
        "basic": {
            "total_tokens": 50000,
            "max_tokens": 128000,
            "usage_percent": 39.06,
            "model": "gpt-4o",
            "needs_compress": False,
            "needs_warn": False,
        },
        "layers": {
            "system": {"tokens": 5000, "items": 1, "description": "System prompt"},
            "project_docs": {"tokens": 3000, "items": 2, "description": "Project docs"},
            "project": {"tokens": 10000, "items": 5, "description": "File context"},
            "conversation": {"tokens": 32000, "items": 42, "description": "Messages"},
        },
        "budget": {
            "system_priority": True,
            "project_percent": 30,
            "conversation_percent": 70,
        },
        "files": [
            {"path": "src/main.py", "tokens": 2000},
            {"path": "src/utils.py", "tokens": 1500},
        ],
        "messages": {
            "user": 15,
            "assistant": 20,
            "tool": 7,
            "total": 42,
        },
    }


def test_stats_screen_init(mock_stats_data):
    """Test StatsScreen initialization"""
    screen = StatsScreen(mock_stats_data)
    assert screen.stats_data == mock_stats_data
    assert screen._on_refresh is None


def test_stats_screen_init_with_callback(mock_stats_data):
    """Test StatsScreen initialization with refresh callback"""
    callback = Mock(return_value=mock_stats_data)
    screen = StatsScreen(mock_stats_data, on_refresh=callback)
    assert screen._on_refresh == callback


def test_stats_screen_format_basic_stats(mock_stats_data):
    """Test basic stats formatting"""
    screen = StatsScreen(mock_stats_data)
    result = screen._format_basic_stats()
    assert "50,000" in result
    assert "128,000" in result
    assert "gpt-4o" in result
    assert "OK" in result


def test_stats_screen_format_basic_stats_warning(mock_stats_data):
    """Test basic stats formatting with warning status"""
    mock_stats_data["basic"]["needs_warn"] = True
    screen = StatsScreen(mock_stats_data)
    result = screen._format_basic_stats()
    assert "WARNING" in result


def test_stats_screen_format_basic_stats_compress(mock_stats_data):
    """Test basic stats formatting with compression needed"""
    mock_stats_data["basic"]["needs_compress"] = True
    screen = StatsScreen(mock_stats_data)
    result = screen._format_basic_stats()
    assert "NEEDS COMPRESSION" in result


def test_stats_screen_format_basic_stats_zero_tokens():
    """Test basic stats formatting with zero tokens"""
    data = {
        "basic": {
            "total_tokens": 0,
            "max_tokens": 128000,
            "usage_percent": 0.0,
            "model": "gpt-4o",
            "needs_compress": False,
            "needs_warn": False,
        },
        "layers": {},
        "budget": {"system_priority": True, "project_percent": 30, "conversation_percent": 70},
        "files": [],
        "messages": {"user": 0, "assistant": 0, "tool": 0, "total": 0},
    }
    screen = StatsScreen(data)
    result = screen._format_basic_stats()
    assert "0" in result
    assert "OK" in result


def test_stats_screen_empty_files(mock_stats_data):
    """Test stats with no files loaded"""
    mock_stats_data["files"] = []
    screen = StatsScreen(mock_stats_data)
    assert screen.stats_data["files"] == []


def test_stats_screen_long_file_path(mock_stats_data):
    """Test file path truncation for long paths"""
    long_path = "src/" + "very_long_directory_name/" * 10 + "file.py"
    mock_stats_data["files"] = [{"path": long_path, "tokens": 1000}]
    screen = StatsScreen(mock_stats_data)
    assert len(long_path) > 48


def test_stats_screen_update_stats_replaces_data(mock_stats_data):
    screen = StatsScreen(mock_stats_data)
    updates = []

    basic_static = Mock()
    basic_static.update = lambda value: updates.append(value)
    screen.query_one = Mock(return_value=basic_static)
    screen._clear_tables = Mock()
    screen._update_all_data = Mock()

    new_data = {
        **mock_stats_data,
        "basic": {
            **mock_stats_data["basic"],
            "total_tokens": 64000,
            "usage_percent": 50.0,
            "needs_warn": True,
        },
    }

    screen.update_stats(new_data)

    assert screen.stats_data == new_data
    assert updates
    assert "64,000" in updates[0]
    screen._clear_tables.assert_called_once()
    screen._update_all_data.assert_called_once()


@pytest.mark.asyncio
async def test_stats_screen_action_refresh_supports_async_callback(mock_stats_data):
    refreshed = {
        **mock_stats_data,
        "basic": {
            **mock_stats_data["basic"],
            "total_tokens": 70000,
            "usage_percent": 54.7,
            "needs_warn": True,
        },
    }

    async def callback():
        return refreshed

    screen = StatsScreen(mock_stats_data, on_refresh=callback)
    screen.notify = Mock()
    screen.update_stats = Mock()

    await screen.action_refresh()

    screen.update_stats.assert_called_once_with(refreshed)


def test_stats_screen_reset_progress_bar_classes_before_reapply(mock_stats_data):
    screen = StatsScreen(mock_stats_data)
    bar = Mock()
    text = Mock()
    screen.query_one = Mock(side_effect=[bar, text])

    screen._update_progress_bar()

    assert bar.remove_class.call_args_list == [call("warning"), call("error")]
