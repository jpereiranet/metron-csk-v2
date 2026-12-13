# ADR 0003 — Four-valued, fail-closed logic over JSON predicates

- **Status:** Accepted (2026-12-12)
- **Context:** The v1 evaluator parsed Python expressions, converted every exception into `unknown`, supported only a subset of operators, and a compliance audit returned `PASS` when all rules were `unknown`.
- **Decision:** Predicates are JSON ASTs over a closed operator set. Evaluation yields `true | false | unknown | error` (Kleene logic for the first three; `error` for malformed predicates or type mismatches and never degraded to `unknown`). Each rule declares `on_unknown`; for `safety` and `compliance` scopes only `block` or `ask` are allowed (database `CHECK` and validator). Compliance verdicts are `PASS | FAIL | INCONCLUSIVE`.
- **Consequences:** Missing data can never produce a pass on a safety or compliance rule; every decision carries an evaluation tree for explanation; the operator set is extended only through an ADR.
- **Reference:** design §7.
