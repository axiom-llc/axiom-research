"""Independent synthetic queue validator before/after benchmark; no real queue data."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
import platform
from pathlib import Path
from statistics import median
import tempfile
import time

from rsi.native import generate, pinned_file, read_registry, propose

ROOT = Path(__file__).resolve().parents[1]


def load(source):
    namespace = {"__name__": "rsi_queue_validator"}
    exec(compile(source, "research_queue_check.py", "exec"), namespace)
    return namespace["validate"]


def fixture(count=300):
    return {
        "schema_version": 1,
        "policy": {
            "owner_repo": "axiom-llc/axiom-research",
            "ordering": ["priority asc", "value_score desc", "created_at asc", "id asc"],
            "statuses": ["QUEUED", "ISSUED", "COMPLETE", "BLOCKED", "REJECTED"],
            "researcher_targets": ["claude-manual", "gemini-manual", "chatgpt"],
            "manager_target": "chatgpt",
            "incremental_hosted_cost_usd": 0,
        },
        "items": [{
            "id": f"RQ-2026-11-08-{i:03d}", "priority": i % 7,
            "value_score": (i * 17) % 100, "status": "QUEUED",
            "target": "chatgpt", "created_at": "2026-11-08",
            "title": "Synthetic", "question": "Synthetic question",
            "objective": "Synthetic objective", "deliverable": ["fixture"],
            "constraints": [],
        } for i in range(count)],
    }


def summarize(samples, operations, left, right):
    if (type(operations) is not int or operations < 1
        or len(samples) < 11
        or any(set(row) != {left, right}
               or any(type(v) not in (int, float)
                      or not math.isfinite(v) or v <= 0
                      for v in row.values())
               for row in samples)):
        raise ValueError("invalid paired timing evidence")

    before = median(row[left] for row in samples)
    after = median(row[right] for row in samples)
    gain = median(row[left] - row[right] for row in samples)
    legacy = 100 * (before - after) / before
    paired = 100 * median(
        (row[left] - row[right]) / row[left] for row in samples)

    status = (
        "MIXED_OR_NONPOSITIVE" if (gain > 0) != (legacy > 0)
        else "POSITIVE_MACHINE_MEASUREMENT" if gain > 0
        else "NONPOSITIVE_MEASUREMENT"
    )

    return {
        "paired_samples": len(samples),
        "operations_per_sample": operations,
        "observed_volume": len(samples) * operations,
        "measurement_unit": "ns/op",
        "baseline_median_ns_per_op": before,
        "candidate_median_ns_per_op": after,
        "paired_median_gain_ns_per_op": gain,
        "gain_percentage": legacy,
        "paired_relative_gain_percentage": paired,
        "positive_pairs": sum(row[left] > row[right] for row in samples),
        "samples_ns_per_op": samples,
        "paired_measurement_status": (
            "POSITIVE_MACHINE_MEASUREMENT" if gain > 0
            else "NONPOSITIVE_MEASUREMENT"
        ),
        "status": status,
    }


def seal(report):
    report["environment"] = {
        "python": platform.python_version(),
        "system": platform.system(),
        "machine": platform.machine(),
        "clock": "perf_counter_ns",
    }
    report["production_frequency"] = None
    report["promotion_authorized"] = False
    report["receipt_sha256"] = sha256(json.dumps(
        report, sort_keys=True, separators=(",", ":"),
        ensure_ascii=True, allow_nan=False).encode()).hexdigest()
    return report


def exhausted(proposal, schema):
    envelope = {
        "schema": schema,
        "repository": proposal["repository"],
        "source_revision": proposal["source_revision"],
        "status": "NO_APPLICABLE_RULE",
        "promotion_authorized": False,
        "mutation_authority": False,
    }
    # Federated exhaustion is a status envelope, not a timing measurement.
    if schema == "axiom-native-rsi/benchmark-v1":
        return envelope
    return seal({**envelope, "candidate_count": 0})


def measure(root=ROOT):
    report = generate(root)
    if not report["candidates"]:
        return exhausted(report, "axiom-native-rsi/benchmark-v1")
    if len(report["candidates"]) != 1:
        raise ValueError("ambiguous benchmark candidate")
    root = root.resolve()
    revision = report["source_revision"]
    rule = read_registry(root, revision)[0]
    source = pinned_file(root, revision, rule["path"])
    if propose(source, rule, revision) != report["candidates"][0]:
        raise ValueError("candidate identity mismatch")
    updated = source.replace(rule["before"], rule["after"], 1)
    before, after = load(source), load(updated)
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "synthetic.json"
        path.write_text(json.dumps(fixture()), encoding="utf-8")
        expected = before(path)
        if expected != after(path):
            raise ValueError("candidate changes queue-validation output")
        # Explicit negative holdout ensures malformed content remains rejected.
        bad = fixture(4)
        bad["items"][0].pop("title")
        path.write_text(json.dumps(bad), encoding="utf-8")
        errors = []
        for fn in (before, after):
            try:
                fn(path)
            except ValueError as exc:
                errors.append(str(exc))
        if len(errors) != 2 or errors[0] != errors[1]:
            raise ValueError("candidate changes failure semantics")
        path.write_text(json.dumps(fixture()), encoding="utf-8")
        samples = []
        for i in range(11):
            pairs = (("before", before), ("after", after)) if i % 2 == 0 else (
                ("after", after), ("before", before))
            sample = {}
            for key, fn in pairs:
                start = time.perf_counter_ns()
                for _ in range(35):
                    fn(path)
                sample[key] = (time.perf_counter_ns() - start) / 35
            samples.append(sample)
    if generate(root, revision) != report:
        raise ValueError("candidate inputs changed")
    return seal({
        "schema": "axiom-native-rsi/benchmark-v1",
        "repository": report["repository"],
        "source_revision": revision,
        "candidate_id": report["candidates"][0]["candidate_id"],
        "source_sha256": sha256(source.encode()).hexdigest(),
        "candidate_sha256": sha256(updated.encode()).hexdigest(),
        "patch_sha256": report["candidates"][0]["patch_sha256"],
        "benchmark_sha256": sha256(pinned_file(
            root, revision, "rsi/benchmark.py").encode()).hexdigest(),
        "workload_id": "synthetic-300-record-queue",
        "workload_sha256": sha256(json.dumps(fixture()).encode()).hexdigest(),
        "workload_provenance": "synthetic 300-record canonical-schema fixture",
        "quality_equivalent": True,
        "mutation_authority": False,
        **summarize(samples, 35, "before", "after"),
    })



if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    result = measure()
    if args.output:
        args.output.write_text(json.dumps(result, sort_keys=True, indent=2)+"\n")
    print(json.dumps(result, sort_keys=True))
