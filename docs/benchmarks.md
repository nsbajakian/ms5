# Generation benchmark

100 seeds per level, first click in the centre. Python 3.14.11 on arm64.

| Level | Seeds | Fail | p50 ms | p95 ms | Max ms | Reseeds | Repairs |
|---|---|---|---|---|---|---|---|
| beginner | 100 | 0 | 1 | 1 | 149 | 0.05 | 1.6 |
| intermediate | 100 | 0 | 3 | 6 | 6 | 0.12 | 15.9 |
| advanced | 100 | 0 | 5 | 8 | 13 | 0.30 | 55.0 |
| expert | 100 | 0 | 39 | 91 | 433 | 1.14 | 271.6 |
| master | 100 | 0 | 13 | 49 | 108 | 0.26 | 75.0 |

| Level | Score min | Score median | Score max | Depth median | T0 | T1 | T2 | T3 |
|---|---|---|---|---|---|---|---|---|
| beginner | 1.5 | 3.5 | 9.0 | 7 | 21.5 | 0.0 | 0.0 | 0.0 |
| intermediate | 8.5 | 14.0 | 30.0 | 18 | 82.6 | 5.4 | 0.0 | 0.0 |
| advanced | 16.0 | 20.8 | 30.0 | 18 | 77.5 | 11.5 | 0.0 | 0.0 |
| expert | 21.5 | 44.0 | 84.0 | 43 | 192.8 | 16.4 | 1.1 | 0.0 |
| master | 24.5 | 44.5 | 74.5 | 39 | 190.2 | 15.0 | 0.1 | 1.0 |

Machine: Apple Silicon Mac (arm64, 10 cores), macOS, Python 3.14.11,
Numba 0.68.1. Generation is sequential (`Generator()`, one worker). The
Numba kernels were compiled and cached before measuring. The first
board of the run still loads them from that cache, which is the
Beginner maximum (149 ms); every later board is unaffected. Scores are
the weighted sum defined in `analysis/metrics.py`; T0–T3 are the mean
number of proof steps per tier.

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
39 ms to 31 ms because about half of Expert boards need a reseed (mean
1.14). Master's median and the small boards stay within noise.
