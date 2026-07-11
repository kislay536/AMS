# AMS experiment — results

## Main comparison (mock agent, pool K=3, decode 300 ms)

| strategy | GPU-idle | warm-hit | in-path cold-start (ms) | tool p50 (ms) | predictor-hit | pool MB |
|---|---|---|---|---|---|---|
| cold | 39.4% | 0.0 | 0.0 | 164.24 | — | 0 |
| warm-pool | 29.7% | 0.487 | 32.79 | 127.94 | — | 1.5 |
| ams:early | 23.8% | 1.0 | 0.0 | 64.02 | 1.0 | 1.6 |
| ams:markov | 27.9% | 0.662 | 21.61 | 127.93 | 0.362 | 1.5 |
| ams:topk | 27.2% | 0.738 | 16.8 | 127.78 | 0.362 | 1.6 |

**AMS-early cuts GPU-idle 39.4% → 23.8%** (40% relative), cold-start fully hidden.

## Pool-size sweep (fixed pool memory — does AMS hold at small K?)

| K | warm-pool GPU-idle / hit | ams:early GPU-idle / hit | ams:topk GPU-idle / hit |
|---|---|---|---|
| 1 | 33.8% / 0.075 | 23.8% / 1.0 | 31.3% / 0.325 |
| 2 | 31.9% / 0.275 | 23.8% / 1.0 | 28.5% / 0.6 |
| 4 | 28.7% / 0.575 | 23.8% / 1.0 | 25.9% / 0.825 |

## Real agent (ollama qwen2.5:0.5b)

| strategy | GPU-idle | warm-hit | tool p50 (ms) | predictor-hit |
|---|---|---|---|---|
| cold | 34.9% | 0.0 | 164.18 | — |
| warm-pool | 33.1% | 0.333 | 127.76 | — |
| ams:early | 28.8% | 1.0 | 64.02 | 1.0 |

