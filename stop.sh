#!/usr/bin/env bash

# Exit immediately if a command fails
set -e

# Project paths
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$PROJECT_ROOT/backend"
FRONTEND_DIR="$PROJECT_ROOT/frontend"

echo "🚀 Starting FocusForge Workspace..."

# 1. Start FastAPI Backend in background
echo "📦 Starting FastAPI backend on http://localhost:8000..."
cd "$BACKEND_DIR"
source venv/bin/activate
uvicorn app.main:app --reload --port 8000 &
BACKEND_PID=$!

# Save PID to file for clean shutdown
echo $BACKEND_PID > "$PROJECT_ROOT/.backend.pid"

# 2. Start React Frontend in background
echo "💻 Starting React frontend on http://localhost:5173..."
cd "$FRONTEND_DIR"
pnpm run dev &
FRONTEND_PID=$!

# Save PID to file for clean shutdown
echo $FRONTEND_PID > "$PROJECT_ROOT/.frontend.pid"

echo "✅ FocusForge is running!"
echo "   - Frontend: http://localhost:5173"
echo "   - Backend:  http://localhost:8000"
echo "   - Docs:     http://localhost:8000/docs"
echo ""
echo "Run './stop.sh' anytime to cleanly terminate all processes."