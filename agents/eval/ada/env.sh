# env.sh - settings shared by the ADA scripts. Edit the ports if someone else on ADA uses them
# (check with:  ss -ltn | grep -E ':15678|:18000').
export N8N_PORT="${N8N_PORT:-15678}"            # n8n UI + webhooks (localhost only)
export CALLBACK_PORT="${CALLBACK_PORT:-18000}"  # run_eval.py receives n8n's results here
# Where Node, n8n and the n8n database are installed. On ADA use your scratch folder,
# not $HOME (small quota). Example: /scratch1/e21-4yp-mcformer/Suvini
export EVAL_BASE="${EVAL_BASE:-/scratch1/e21-4yp-mcformer/Suvini}"
export N8N_USER_FOLDER="${N8N_USER_FOLDER:-$EVAL_BASE/.n8n-physio-eval}"   # n8n database + credentials
export N8N_VERSION="${N8N_VERSION:-latest}"     # set to the version you run on your PC, e.g. 1.92.2

# n8n settings for a shared server: listen on localhost only, http behind an SSH tunnel
export N8N_LISTEN_ADDRESS=127.0.0.1
export N8N_SECURE_COOKIE=false
export N8N_DIAGNOSTICS_ENABLED=false
export GENERIC_TIMEZONE=Asia/Colombo
export WEBHOOK_URL="http://127.0.0.1:${N8N_PORT}/"

# Node from nvm (installed by setup_ada.sh)
export NVM_DIR="${NVM_DIR:-$EVAL_BASE/.nvm}"
export npm_config_cache="${npm_config_cache:-$EVAL_BASE/.npm-cache}"
if [ -s "$NVM_DIR/nvm.sh" ]; then . "$NVM_DIR/nvm.sh"; nvm use --silent default >/dev/null 2>&1 || true; fi
export PYTHONUNBUFFERED=1
