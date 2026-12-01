#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

if command -v cow-db-branch >/dev/null 2>&1; then
  CLI="cow-db-branch"
elif [[ -x "$REPO_ROOT/.venv/bin/cow-db-branch" ]]; then
  CLI="$REPO_ROOT/.venv/bin/cow-db-branch"
else
  echo "Error: cow-db-branch not found in PATH or $REPO_ROOT/.venv/bin/cow-db-branch" >&2
  exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

cd "$TMP_DIR"

python3 -c '
import sqlite3
conn = sqlite3.connect("app.db")
conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT)")
conn.executemany("INSERT INTO users (email) VALUES (?)", [(f"user{i}@example.com",) for i in range(1, 21)])
conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, user_id INTEGER, amount INTEGER)")
conn.executemany("INSERT INTO orders (user_id, amount) VALUES (?, ?)", [(i, i * 100) for i in range(1, 21)])
conn.commit()
conn.close()
'

echo "=== 1. Initialize store ==="
"$CLI" init --db app.db

echo ""
echo "=== 2. Create CoW branch ==="
"$CLI" branch feat-migration

echo ""
echo "=== 3. Create subsetted branch (max 5 rows/table) ==="
"$CLI" subset main dev-seed --limit 5

echo ""
echo "=== 4. Diff main vs dev-seed ==="
"$CLI" diff main dev-seed

echo ""
echo "=== 5. List branches ==="
"$CLI" list
