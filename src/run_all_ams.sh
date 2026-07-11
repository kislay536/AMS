#!/usr/bin/env bash
# Full AMS experiment: main strategy comparison + pool-size sweep + real-agent runs.
cd "$(dirname "$0")"
export PATH=/home/kislay/.local/bin:$PATH
export LD_LIBRARY_PATH=/home/kislay/.local/lib/ollama

echo "### MAIN COMPARISON (mock agent, pool K=3, reps=2, decode=300ms) ###"
for s in cold warm-pool ams:early ams:markov ams:topk; do
  python3 run_experiment.py --strategy "$s" --agent mock --pool 3 --reps 2 --decode-ms 300 \
    --out "ams_main_${s/:/_}.json" 2>/dev/null | grep -E '===|GPU-idle|warm-hit|in-path|predictor'
done

echo; echo "### POOL-SIZE SWEEP (mock, reps=1) — AMS vs warm-pool at fixed pool memory ###"
for K in 1 2 4; do
  for s in warm-pool ams:early ams:topk; do
    python3 run_experiment.py --strategy "$s" --agent mock --pool "$K" --reps 1 --decode-ms 300 \
      --out "ams_sweep_${s/:/_}_k${K}.json" 2>/dev/null | grep -E 'GPU-idle' | sed "s/^/  K=$K $s /"
  done
done

echo; echo "### REAL AGENT (ollama qwen2.5:0.5b, pool K=3, reps=2) ###"
for s in cold warm-pool ams:early; do
  python3 run_experiment.py --strategy "$s" --agent real --pool 3 --reps 2 \
    --out "ams_real_${s/:/_}.json" 2>/dev/null | grep -E '===|GPU-idle|warm-hit|predictor'
done
echo "DONE_ALL_AMS"
