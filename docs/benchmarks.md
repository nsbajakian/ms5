# Generation benchmark

100 seeds per level, first click in the centre. Python 3.14.11 on arm64.

| Level | Seeds | Fail | p50 ms | p95 ms | Max ms | Reseeds | Repairs |
|---|---|---|---|---|---|---|---|
| beginner | 100 | 0 | 1 | 1 | 149 | 0.05 | 1.6 |
| intermediate | 100 | 0 | 3 | 6 | 6 | 0.12 | 15.9 |
| advanced | 100 | 0 | 5 | 8 | 13 | 0.30 | 55.0 |
| expert | 100 | 0 | 39 | 91 | 433 | 1.14 | 271.6 |
| master | 100 | 0 | 13 | 49 | 108 | 0.26 | 75.0 |

| Level | Score min | Score p5 | Score median | Score p95 | Score max | Depth median | T0 | T1 | T2 | T3 |
|---|---|---|---|---|---|---|---|---|---|---|
| beginner | 1.5 | 2.0 | 3.4 | 5.7 | 8.3 | 7 | 21.5 | 0.0 | 0.0 | 0.0 |
| intermediate | 110.3 | 111.9 | 118.7 | 127.8 | 137.1 | 18 | 82.6 | 5.4 | 0.0 | 0.0 |
| advanced | 124.8 | 125.4 | 129.1 | 134.6 | 138.1 | 18 | 77.5 | 11.5 | 0.0 | 0.0 |
| expert | 222.2 | 230.3 | 243.8 | 253.9 | 259.7 | 43 | 192.8 | 16.4 | 1.1 | 0.0 |
| master | 328.3 | 334.4 | 344.8 | 356.1 | 360.2 | 39 | 190.2 | 15.0 | 0.1 | 1.0 |

Machine: Apple Silicon Mac (arm64, 10 cores), macOS, Python 3.14.11,
Numba 0.68.1. Generation is sequential (`Generator()`, one worker). The
Numba kernels were compiled and cached before measuring. The first
board of the run still loads them from that cache, which is the
Beginner maximum (149 ms); every later board is unaffected. T0–T3 are the
mean number of proof steps per tier.

Scores use the tier-band formula in `analysis/metrics.py`: the hardest
tier a proof needs sets a 100-point band (T0 0–100, T1 100–200, T2
200–300, T3 300–400), and within the band
`raw = T1 + 5·T2 + 10·T3 + Overlap + 0.25·depth` is squashed as
`100·raw / (raw + 50)`. Generation is unchanged by the score, so the
timing table above still applies; the score table was regenerated on
the same 100 seeds.

Beginner, Intermediate/Advanced (both T1), Expert and Master occupy
disjoint bands, so those boundaries separate completely. Intermediate
and Advanced share the T1 band and overlap: Intermediate's p95 (127.8)
is above Advanced's p5 (125.4), and 13 of 100 Intermediate boards score
at or above Advanced's minimum. That overlap is real, not a weighting
problem: 4 of these 100 Intermediate boards meet Advanced's own floor
(≥ 10 T1 steps and ≥ 3 Overlap), so they are Advanced-hard.

## Parallel generation (workers = 4)

The same 100 seeds, Expert and Master only, with a warmed pool. The app
uses up to 4 workers. Results are identical to sequential generation;
only the time differs.

| Level | Workers | p50 ms | p95 ms | Max ms |
|---|---|---|---|---|
| expert | 1 | 39 | 95 | 432 |
| expert | 4 | 31 | 64 | 393 |
| master | 1 | 13 | 49 | 108 |
| master | 4 | 15 | 36 | 108 |

Parallel attempts help most on boards that need reseeds. They cut the
p95 by about a quarter to a third, and Expert's median improves from
39 ms to 31 ms, since Expert boards need the most reseeds (1.14 on
average). Master's median and the small boards stay within noise.
