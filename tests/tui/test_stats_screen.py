"""Tests for StatsScreen"""

import pytest
from unittest.mock import Mock, MagicMock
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


def test_stats_screen_format_basic_stats(mock_stats_data):
    """Test basic stats formatting"""
    screen = StatsScreen(mock_stats_data)
    result = screen._format_basic_stats()
    assert "50,000" in result
    assert "128,000" in result
    assert "gpt-4o" in result
