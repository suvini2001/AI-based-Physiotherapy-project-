#!/usr/bin/env bash
# Wait for a GPU with >= 12 GB free, then start Ollama on it and redo the failed single-agent runs.
cd /scratch1/e21-4yp-mcformer/Suvini/AI-based-Physiotherapy-project-/agents/eval
source ada/env.sh
source .venv/bin/activate
while true; do
  gpu=$(nvidia-smi --query-gpu=index,memory.free --format=csv,noheader,nounits | awk -F', ' '$2>=12000 {print $1; exit}')
  [ -n "$gpu" ] && break
  echo "$(date '+%F %T') no GPU with 12 GB free - waiting 5 min"
  sleep 300
done
echo "$(date '+%F %T') using GPU $gpu"
sed -i "s/CUDA_VISIBLE_DEVICES=[0-9]*/CUDA_VISIBLE_DEVICES=$gpu/" ada/start_ollama.sh
tmux kill-session -t ollama 2>/dev/null
tmux new -d -s ollama "bash ada/start_ollama.sh; bash"
sleep 15
curl -s http://127.0.0.1:11435/api/generate -d '{"model":"qwen2.5:14b","prompt":"Say OK","stream":false}' | head -c 120; echo
python - <<'E'
import json, glob, shutil, os
os.makedirs("results/failed_single", exist_ok=True)
n = 0
for f in glob.glob("results/runs/single_agent/*__r*.json"):
    if json.load(open(f))["status"] != "ok":
        shutil.move(f, "results/failed_single/"); n += 1
print("moved", n)
E
python run_eval.py --config config.ada.yaml --systems single_agent
python score.py --config config.ada.yaml
echo "$(date '+%F %T') done"
