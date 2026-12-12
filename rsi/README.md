# Research-source optimization (RSI) — bounded engineering experiment

This directory contains a **source-anchored candidate generator, regression tests, and comparative measurements**, not an autonomously deployed research or code-modification service.

## What the experiment demonstrates

- A registered Python transformation proposes replacing `REQUIRED - set(item)` with `REQUIRED.difference(item)` in `research_queue_check.py` without altering the tracked source.
- The generator binds the candidate to the exact source identity, emits a unified diff, and evaluates a synthetic 300-record fixture, invalid-input holdouts, and paired benchmark observations.
- The [November 8 implementation review](implementation-review-2026-11-08.md) reports additional real-queue paired measurements: **2.757% median improvement on Python 3.11** and **4.299% on Python 3.12** under the recorded workload and environment. These are measured machine-side results, not generalized production gains.

## Status and limitations

**Review complete; implementation held.** The source change has **not** been applied. The existing generator would become saturated after applying its only registered transformation; the review requires a compatible registry transition, broader workload validation, and a separately authorized implementation. No deployed agent, externally executed research, revenue result, or uninterrupted production optimization is claimed.

## Inspect

- [Generator](native.py) and [registered rule](generators.json)
- [Generator tests](test_native.py), [representative test](test_representative.py), and [benchmark](benchmark.py)
- [Complete independent review and measured limitations](implementation-review-2026-11-08.md)

Treat the recorded results as a narrow engineering example of source-bound experimentation, review, and explicit non-promotion—not as a proven general optimization framework.

## Revision integrity

The generator verifies exact committed registry, source and validation
script bytes. Both benchmark paths reconstruct the source-bound proposal;
the current-queue experiment additionally verifies committed workload
bytes. Paired gain percentages use median paired relative improvement. Historical
measurements retain their original definitions and scope.

## Measurement compatibility

The existing gain_percentage field retains its federated v1 definition.
Paired relative gain (`paired_relative_gain_percentage`) and signed paired
latency gain (`paired_median_gain_ns_per_op`) are recorded separately.
Conflicting signs produce MIXED_OR_NONPOSITIVE. Measurement receipts include
`samples_ns_per_op`, exact digests, workload identity, environment and a
canonical receipt hash. The current-queue receipt uses the same signed fields
with `base` and `candidate` timing keys; earlier archived receipts retain their
original field names and definitions.

An exhausted generator emits a read-only NO_APPLICABLE_RULE benchmark envelope
binding the repository and revision without timing or promotion claims. The
separate current-queue exhaustion receipt retains its sealed metadata. Director
independently checks applicability before accepting the federated envelope.
Regression tests retain transformation and measurement coverage in an isolated
pre-application fixture after saturation. This compatibility does not authorize
the source optimization.
