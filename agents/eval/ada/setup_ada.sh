#!/usr/bin/env bash
# setup_ada.sh - one-time setup of n8n + the evaluation scripts on ADA, without Docker or root.
# Run from agents/eval:   bash ada/setup_ada.sh
set -eo pipefail   # no -u: nvm.sh uses unset variables
cd "$(dirname "$0")/.."            # agents/eval
source ada/env.sh
mkdir -p "$EVAL_BASE" "$NVM_DIR" "$N8N_USER_FOLDER" "$npm_config_cache"
chmod 700 "$N8N_USER_FOLDER"          # your API keys will be stored here
echo "Installing under $EVAL_BASE"

echo "== 1. Python"
PY=$(command -v python3 || true)
[ -n "$PY" ] || { echo "python3 not found - ask the ADA admin or load a module (module avail python)"; exit 1; }
"$PY" -c 'import sys; assert sys.version_info >= (3, 10), sys.version' \
  || { echo "Python 3.10+ needed (try: module load python/3.11)"; exit 1; }
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

echo "== 2. Node.js 22 via nvm (under \$EVAL_BASE, so npm -g needs no root)"
if [ ! -s "$NVM_DIR/nvm.sh" ]; then
  curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | NVM_DIR="$NVM_DIR" PROFILE=/dev/null bash
fi
. "$NVM_DIR/nvm.sh"
nvm install 24
nvm alias default 24
nvm use 24
node --version

echo "== 3. n8n ${N8N_VERSION}"
[ -x "$(npm prefix -g)/bin/n8n" ] || npm install -g "n8n@${N8N_VERSION}"
n8n --version

echo "== 4. Import the 6 workflows the webhook pipelines need (callback URL -> 127.0.0.1:${CALLBACK_PORT})"
mkdir -p ada/workflows_ada
for f in "B3-lookup cues.json" "B5-Safety Agent.json" "B7-Final Check.json" \
         "B4-Coaching Agent_with_Safety Agent.json" "integration_pipeline.json" "single_agent_pipeline.json"; do
  sed "s#http://host.docker.internal:8000#http://127.0.0.1:${CALLBACK_PORT}#g" "../workflows/$f" > "ada/workflows_ada/$f"
  n8n import:workflow --input="ada/workflows_ada/$f"
done

echo "== 5. config.ada.yaml"
cat > config.ada.yaml <<YAML
# written by ada/setup_ada.sh - edit notes / repeats / pause as needed
callback: {host: 127.0.0.1, port: ${CALLBACK_PORT}, agent_key: ""}
run: {repeats: 5, timeout_s: 180, pause_s: 4.0, workers: 1}
systems:
  multi_agent: {type: webhook, url: "http://127.0.0.1:${N8N_PORT}/webhook/session-completed"}
  single_agent: {type: webhook, url: "http://127.0.0.1:${N8N_PORT}/webhook/session-completed-single"}
  template: {type: template}
notes:
  multi_agent: "model=?, temperature=?, commit=$(git rev-parse --short HEAD 2>/dev/null || echo ?)"
  single_agent: "same model and settings as multi_agent, one agent, commit=$(git rev-parse --short HEAD 2>/dev/null || echo ?)"
YAML

cat <<MSG

Setup done. Next (once):
  1. Start n8n here:            bash ada/start_n8n.sh
  2. On your PC, open a tunnel: ssh -N -L ${N8N_PORT}:127.0.0.1:${N8N_PORT} $(whoami)@<ada-address>
  3. Browse to http://localhost:${N8N_PORT}, create the owner account, add your Gemini and
     OpenRouter credentials, attach them to every chat-model node (B4, B5, integration_pipeline),
     set MODEL in 'Prepare B7 input', save, and ACTIVATE 'PhysioTrack Integration - session-completed'.
     Do the same for 'PhysioTrack Single Agent - session-completed-single' (one chat-model node).
  4. Smoke test (second terminal):  source .venv/bin/activate && python make_cases.py --config config.ada.yaml \\
        && python run_eval.py --config config.ada.yaml --cases "s_*" --repeats 1 && python score.py --config config.ada.yaml
Then start the long run with tmux or sbatch (see ada/README_ADA.md).
MSG
