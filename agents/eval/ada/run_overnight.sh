#!/usr/bin/env bash
# run_overnight.sh - start n8n (if needed) and the full evaluation, then wait for both.
# Used inside tmux or by eval_job.sbatch. Run from agents/eval:  bash ada/run_overnight.sh
set -eo pipefail   # no -u: nvm.sh uses unset variables
cd "$(dirname "$0")/.."
source ada/env.sh
source .venv/bin/activate
mkdir -p logs
STAMP=$(date +%Y%m%d-%H%M)
N8N_PID=""
if ! curl -sf "http://127.0.0.1:${N8N_PORT}/healthz" >/dev/null 2>&1; then
  n8n start > "logs/n8n-${STAMP}.log" 2>&1 &
  N8N_PID=$!
  trap '[ -n "$N8N_PID" ] && kill "$N8N_PID" 2>/dev/null || true' EXIT
  echo "waiting for n8n on port ${N8N_PORT} ..."
  for i in $(seq 1 60); do
    curl -sf "http://127.0.0.1:${N8N_PORT}/healthz" >/dev/null 2>&1 && break
    sleep 5
  done
  curl -sf "http://127.0.0.1:${N8N_PORT}/healthz" >/dev/null || { echo "n8n did not start - see logs/n8n-${STAMP}.log"; exit 1; }
fi
echo "n8n is up. Starting evaluation at $(date)"
python run_all.py --config config.ada.yaml 2>&1 | tee "logs/eval-${STAMP}.log"
echo "Finished at $(date). Results in agents/eval/results and agents/eval/ratings"
