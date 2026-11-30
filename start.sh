#!/usr/bin/env bash

# Exit on error
set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$PROJECT_ROOT/backend"
FRONTEND_DIR="$PROJECT_ROOT/frontend"

echo "🚀 Starting FocusForge Workspace..."

# Cleanup handler on Ctrl+C (SIGINT), SIGTERM, or script exit
cleanup() {
  echo ""
  echo "🛑 Shutting down FocusForge cleanly..."
  
  if [ -n "$BACKEND_PID" ]; then
    kill -TERM "$BACKEND_PID" 2>/dev/null || true
  fi
  
  if [ -n "$FRONTEND_PID" ]; then
    kill -TERM "$FRONTEND_PID" 2>/dev/null || true
  fi

  # Fallback check to release ports 8000 & 5173
  lsof -ti:8000 | xargs kill -9 2>/dev/null || true
  lsof -ti:5173 | xargs kill -9 2>/dev/null || true

  echo "✨ All processes terminated cleanly."
  exit 0
}

# Trap Ctrl+C (SIGINT), SIGTERM, and EXIT
trap cleanup SIGINT SIGTERM EXIT

# 1. Start FastAPI Backend
echo "📦 Starting FastAPI backend on http://localhost:8000..."
cd "$BACKEND_DIR"
source venv/bin/activate
uvicorn app.main:app --reload --port 8000 &
BACKEND_PID=$!

# 2. Start React Frontend
echo "💻 Starting React frontend on http://localhost:5173..."
cd "$FRONTEND_DIR"
pnpm run dev &
FRONTEND_PID=$!

echo ""
echo "✅ FocusForge is live!"
echo "   - Frontend: http://localhost:5173"
echo "   - Backend:  http://localhost:8000"
echo "   - Docs:     http://localhost:8000/docs"
echo ""
echo "Press [Ctrl+C] anytime to stop all services."

# Keep script running in foreground so Ctrl+C triggers cleanup
wait