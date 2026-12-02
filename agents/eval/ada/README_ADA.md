# Running the agent evaluation on ADA (so you can shut down your PC)

Everything (n8n, the callback receiver, the scripts) runs on ADA. Your PC is only
needed for the one-time n8n setup through an SSH tunnel. No GPU and no root are needed.

## 0. Check what ADA allows (5 minutes)

```bash
ssh <you>@<ada-address>
python3 --version                    # need 3.10+  (else: module avail python; module load python/3.11)
which tmux screen sbatch             # tmux/screen = method A; sbatch = SLURM, method B
curl -sI https://openrouter.ai | head -1                       # the LLM APIs must be reachable
curl -sI https://generativelanguage.googleapis.com | head -1
quota -s 2>/dev/null || df -h ~      # n8n + node need about 1.5 GB in your home folder
```

If ADA uses SLURM, also check that compute nodes reach the internet:
`srun --time=5 --pty curl -sI https://openrouter.ai | head -1`.
Ask the admin if long-running processes are allowed on the login node; if not, use method B.

## 1. Copy the project and set up (once)

```bash
git clone https://github.com/suvini2001/AI-based-Physiotherapy-project-.git
cd AI-based-Physiotherapy-project-
git apply ~/physiotrack_agent_fixes.patch     # copy the patch there first (scp)
cd agents/eval
bash ada/setup_ada.sh
```

Install location: `ada/env.sh` sets `EVAL_BASE=/scratch1/e21-4yp-mcformer/Suvini`; Node,
n8n and the n8n database (with your API keys, `chmod 700`) go there, not in `$HOME`.
Change `EVAL_BASE` if you use another folder.

`setup_ada.sh` installs Node (via nvm) and n8n in your home folder, creates the Python
venv, imports the 5 workflows the pipeline needs (B3, B5, B7, B4, integration) with the
callback URL changed to `127.0.0.1:18000`, and writes `config.ada.yaml`.

If `npm install -g n8n` fails because a download is blocked, use the official container
instead (most clusters have Apptainer/Singularity):
`apptainer exec docker://n8nio/n8n n8n --version`; then in the scripts replace `n8n` with
`apptainer exec --bind $HOME docker://n8nio/n8n n8n`.

Ports: n8n uses 15678 and the receiver 18000, both on localhost only. If someone else uses
them (`ss -ltn | grep -E ':15678|:18000'`), change them in `ada/env.sh` and run setup again.

## 2. Credentials and activation (once, needs your PC for ~10 minutes)

```bash
# on ADA (terminal 1)
bash ada/start_n8n.sh
```
```bash
# on your PC (PowerShell or terminal) - keeps a tunnel open
ssh -N -L 15678:127.0.0.1:15678 <you>@<ada-address>
```

Open http://localhost:15678 on your PC, create the owner account, then:
1. Credentials -> add your Gemini and OpenRouter keys.
2. Open B4, B5 and the integration workflow; attach the credentials to every chat-model
   node; set the OpenRouter model explicitly; save.
3. In the integration workflow, set `MODEL` in **Prepare B7 input**, save, and **Activate** it.

Smoke test on ADA (terminal 2):
```bash
cd ~/AI-based-Physiotherapy-project-/agents/eval && source .venv/bin/activate
python make_cases.py --config config.ada.yaml
python run_eval.py --config config.ada.yaml --cases "s_*" --repeats 1
python score.py --config config.ada.yaml
```
All 4 runs should be `ok`. Then stop n8n in terminal 1 (Ctrl+C) - the overnight run starts
its own. Never run two n8n instances on the same `$EVAL_BASE/.n8n-physio-eval` folder.

## 3A. Overnight run with tmux (login node allowed)

```bash
cd ~/AI-based-Physiotherapy-project-/agents/eval
tmux new -s eval
bash ada/run_overnight.sh
```
Press **Ctrl+B, then D** to detach. Log out and shut down your PC. It keeps running.

Next morning: `ssh` in and `tmux attach -t eval` (or `tail logs/eval-*.log`).
(`screen -S eval` / Ctrl+A D / `screen -r eval` works the same if tmux is missing.)

## 3B. Overnight run as a SLURM job

```bash
cd ~/AI-based-Physiotherapy-project-/agents/eval
sinfo                                   # if a partition is required, add it to ada/eval_job.sbatch
sbatch ada/eval_job.sbatch
squeue -u $USER                         # is it running?
tail -f slurm-physio-agent-eval-<jobid>.out
```
The job starts n8n, waits for it, runs everything and stops n8n. The 12-hour limit is set
in the file; if the job is stopped early, `sbatch` it again - finished runs are skipped.

## 4. Get the results onto your PC

```bash
scp -r <you>@<ada-address>:~/AI-based-Physiotherapy-project-/agents/eval/results .
scp -r <you>@<ada-address>:~/AI-based-Physiotherapy-project-/agents/eval/ratings .
```

## Notes
- Only synthetic cases until your supervisor approves real session data (ADA is shared).
- Your API keys live in `$EVAL_BASE/.n8n-physio-eval`; setup makes it private (`chmod 700`).
  Scratch is shared with your group, so check with `ls -ld` that only you can read it.
- Scratch folders are often cleaned after some weeks: copy `results/` and `ratings/` off ADA.
- Raising `pause_s` in `config.ada.yaml` avoids free-tier rate limits; the run takes longer
  but nobody is waiting for it.
