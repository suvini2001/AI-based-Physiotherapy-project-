#!/usr/bin/env bash
# start_n8n.sh - start n8n on ADA (localhost only). Run from agents/eval:  bash ada/start_n8n.sh
set -eo pipefail   # no -u: nvm.sh uses unset variables
cd "$(dirname "$0")/.."
source ada/env.sh
if curl -sf "http://127.0.0.1:${N8N_PORT}/healthz" >/dev/null 2>&1; then
  echo "n8n already running on port ${N8N_PORT}"; exit 0
fi
exec n8n start
