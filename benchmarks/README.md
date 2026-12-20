Agent task suites and the distillation gold set (milestones M4 and M8). Each task exists in English and Spanish with the same expected outcome.

## Mining suite (roadmap MP2, MP10)

`mining_corpus.py` generates a deterministic **synthetic** trace corpus with a known ground truth; `mining_suite.py` mines a method from it and compares it with the curated `MTH-000001`. A pass means the pipeline recovers a known process. It does not show that a method mined from real agent runs beats a curated one.

## Goal suite (ADR 0019)

`goal_suite.py` drives the goal G0 through `csk_advance` as an application would, with a simulated application
and fixed answers. It checks that a profile is never exported over the limits without an explicit yes, what is
asked, the limits passed to the application and that runs are recorded.

```powershell
conda run -n metron-csk-v2 python -m benchmarks.goal_suite
```

It is deterministic and uses no language model: it does not show that an agent chooses `csk_run_goal`, nor that
the application measures correctly. The questions of the service exist only in English.
