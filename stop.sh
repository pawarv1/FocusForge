#!/usr/bin/env bash

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_PID_FILE="$PROJECT_ROOT/.backend.pid"
FRONTEND_PID_FILE="$PROJECT_ROOT/.frontend.pid"

echo "🛑 Stopping FocusForge Workspace..."

# 1. Stop via PID files if present
for PID_FILE in "$BACKEND_PID_FILE" "$FRONTEND_PID_FILE"; do
  if [ -f "$PID_FILE" ]; then
    PID=$(cat "$PID_FILE")
    if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
      kill -TERM "$PID" 2>/dev/null || true
    fi
    rm -f "$PID_FILE"
  fi
done

# 2. Fallback check to release ports 8000 & 5173 (works even when started via foreground start.sh)
lsof -ti:8000 | xargs kill -9 2>/dev/null || true
lsof -ti:5173 | xargs kill -9 2>/dev/null || true

echo "✨ All FocusForge processes stopped and ports 8000 & 5173 released."