# ADR 0007: A compliance PASS requires facts attested by the application

- Status: accepted
- Date: 2026-12-16

## Context

`csk_evaluate` merged caller-supplied `metrics` and observations into one fact set. An agent could obtain
an ISO 19264-1 Level A `PASS` by typing numbers, with no capture and no calibration. The `source` argument
of `csk_observe` does not help: it is a tool argument, so the agent chooses it.

## Decision

1. A fact is **attested** only if it is recorded by `csk_observe` over a request that carries the HTTP header
   `X-Metron-Fact-Origin: app` and a non-empty `evidence_ref`. The header is set by application code. It is
   not a tool argument and cannot be requested through the payload.
2. The last write of a variable decides: an unattested observation voids an earlier attestation. Values
   passed in the `metrics` argument are never attested.
3. A compliance rule that evaluates to true over any unattested variable is reported as
   `outcome = blocked`, `action = require_app_evidence`, and the verdict cannot be `PASS`; it is
   `INCONCLUSIVE`. A compliance rule that evaluates to false still yields `FAIL`.
4. `csk_report` shows `compliance_verdict` only if that variable is attested.
5. Safety and applicability rules keep evaluating over all facts, so agents can still plan and simulate.

## Consequences

- Until an application records its measurements with the header, every positive compliance evaluation is
  `INCONCLUSIVE`. This is intended.
- The header separates the agent from the application that proxies its tool calls. It is not a defence
  against a holder of the bearer token. Signed attestations would be needed for third-party certification.
