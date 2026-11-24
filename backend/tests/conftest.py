"""Shared fixtures: an isolated SQLite database per test and a CSV writer."""

from __future__ import annotations

import csv
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from spinedge.db.session import get_engine, init_db, make_session_factory

CsvWriter = Callable[[str, list[dict[str, object]]], Path]


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    """A session on a fresh file-backed SQLite database."""
    engine = get_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    init_db(engine)
    with make_session_factory(engine)() as s:
        yield s
    engine.dispose()


@pytest.fixture
def write_csv(tmp_path: Path) -> CsvWriter:
    """Write a list of dicts to ``tmp_path/<name>`` and return the path."""

    def _write(name: str, rows: list[dict[str, object]]) -> Path:
        path = tmp_path / name
        header: list[str] = []
        for row in rows:
            header.extend(k for k in row if k not in header)
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=header)
            writer.writeheader()
            writer.writerows(rows)
        return path

    return _write


def match_row(**overrides: object) -> dict[str, object]:
    """A valid completed match row; override any column."""
    row: dict[str, object] = {
        "match_id": "M1",
        "start_time": "2025-03-01T10:00:00Z",
        "competition": "Test League",
        "player_a": "Alice Ace",
        "player_b": "Bob Block",
        "best_of": 5,
        "status": "completed",
        "winner": "A",
        "set_scores": "11-9,8-11,11-7,11-5",
    }
    row.update(overrides)
    return row


def odds_row(**overrides: object) -> dict[str, object]:
    """A valid pre-match odds row; override any column."""
    row: dict[str, object] = {
        "match_id": "M1",
        "bookmaker": "Book",
        "odds_a": 1.80,
        "odds_b": 2.00,
        "captured_at": "2025-03-01T09:55:00Z",
        "kind": "closing",
    }
    row.update(overrides)
    return row
