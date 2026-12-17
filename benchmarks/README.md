Agent task suites and the distillation gold set (milestones M4 and M8). Each task exists in English and Spanish with the same expected outcome.

## Mining suite (roadmap MP2, MP10)

`mining_corpus.py` generates a deterministic **synthetic** trace corpus with a known ground truth; `mining_suite.py` mines a method from it and compares it with the curated `MTH-000001`. A pass means the pipeline recovers a known process. It does not show that a method mined from real agent runs beats a curated one.
