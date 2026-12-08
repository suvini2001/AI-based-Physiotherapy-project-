#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
export CUDA_VISIBLE_DEVICES=0 OLLAMA_VULKAN=0 OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_NUM_PARALLEL=1
export OLLAMA_HOST=127.0.0.1:11435 OLLAMA_MODELS=$EVAL_BASE/ollama/models OLLAMA_KEEP_ALIVE=24h
exec $EVAL_BASE/ollama/bin/ollama serve
