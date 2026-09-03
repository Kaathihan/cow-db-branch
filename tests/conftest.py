"""Shared pytest fixtures for cow-db-branch tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest


@pytest.fixture
def sample_sqlite_db(tmp_path: Path) -> Path:
    """Create a sample SQLite database with users, orders, index, and view."""
    db_path = tmp_path / "app.db"
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            plan TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            amount_cents INTEGER NOT NULL
        )
        """
    )
    cur.execute("CREATE INDEX idx_orders_user_id ON orders(user_id)")
    cur.execute(
        "CREATE VIEW pro_users AS SELECT id, email FROM users WHERE plan = 'pro'"
    )

    cur.executemany(
        "INSERT INTO users (email, plan) VALUES (?, ?)",
        [(f"user{i}@example.com", "pro" if i % 2 == 0 else "free") for i in range(50)],
    )
    cur.executemany(
        "INSERT INTO orders (user_id, amount_cents) VALUES (?, ?)",
        [((i % 50) + 1, 1000 + i) for i in range(250)],
    )
    conn.commit()
    conn.close()
    return db_path
