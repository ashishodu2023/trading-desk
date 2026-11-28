#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../apps/frontend"
if [[ ! -d node_modules ]]; then
  npm install
fi
exec npm run dev -- --host 127.0.0.1 --port "${PORT:-5173}"
