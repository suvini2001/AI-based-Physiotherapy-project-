#!/bin/bash
# eval_job.sbatch - run the whole evaluation as a SLURM job (no GPU needed).
# Submit from agents/eval:   sbatch ada/eval_job.sbatch
# Check the partition name with `sinfo` and add  #SBATCH --partition=<name>  if ADA requires one.
#SBATCH --job-name=physio-agent-eval
#SBATCH --time=12:00:00
#SBATCH --cpus-per-task=2
#SBATCH --mem=4G
#SBATCH --output=slurm-%x-%j.out
set -eo pipefail   # no -u: nvm.sh uses unset variables
cd "${SLURM_SUBMIT_DIR}"
mkdir -p logs
bash ada/run_overnight.sh
