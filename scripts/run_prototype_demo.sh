#!/usr/bin/env bash
# Start an isolated, disposable local prototype with seeded demonstration data.
# It deliberately overrides DATABASE_URL so backend/.env and remote databases
# are never used by this demo command.
set -euo pipefail

DEMO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEMO_DB="$DEMO_ROOT/.tmp/prototype-demo.sqlite3"
DEMO_PYTHON="$DEMO_ROOT/.venv/bin/python"

if [[ ! -x "$DEMO_PYTHON" ]]; then
  echo "Missing .venv. Follow docs/SETUP.md to install project dependencies." >&2
  exit 1
fi

mkdir -p "$DEMO_ROOT/.tmp"
export APP_ENV=development
export DATABASE_URL="sqlite:///$DEMO_DB"
export SECRET_KEY="prototype-only-local-secret-not-for-deployment"
export API_BASE_URL="http://127.0.0.1:8001/api/v1"

cd "$DEMO_ROOT/backend"
"$DEMO_PYTHON" -m alembic upgrade head
cd "$DEMO_ROOT"
"$DEMO_PYTHON" scripts/seed_database.py
"$DEMO_PYTHON" scripts/build_frontend.py

(cd "$DEMO_ROOT/backend" && exec "$DEMO_PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port 8001) &
DEMO_API_PID=$!
python3 -m http.server 5501 --bind 127.0.0.1 --directory "$DEMO_ROOT/frontend/dist" &
DEMO_WEB_PID=$!
trap 'kill "$DEMO_API_PID" "$DEMO_WEB_PID" 2>/dev/null || true' INT TERM EXIT

echo "Prototype app: http://127.0.0.1:5501"
echo "About us: http://127.0.0.1:5501/about.html"
echo "API docs: http://127.0.0.1:8001/docs"
echo "Database: isolated local SQLite demo at .tmp/prototype-demo.sqlite3"
wait "$DEMO_API_PID" "$DEMO_WEB_PID"
