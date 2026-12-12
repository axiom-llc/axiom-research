"""Research native RSI: source binding, safe patch, rollback and semantic holdouts."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from rsi.native import GenerationError, generate, propose, validate_rule
from rsi.benchmark import fixture, load, summarize, measure
from research_queue_check import validate as validate_queue

ROOT = Path(__file__).resolve().parents[1]
RULE = json.loads((ROOT / "rsi/generators.json").read_text())["rules"][0]
CURRENT_SOURCE = (ROOT / RULE["path"]).read_text()
APPLIED = (CURRENT_SOURCE.count(RULE["before"]) == 0
           and CURRENT_SOURCE.count(RULE["after"]) == 1)
# Keep exercising the original transformation after verified saturation.
SOURCE = (CURRENT_SOURCE.replace(RULE["after"], RULE["before"], 1)
          if APPLIED else CURRENT_SOURCE)


class NativeRSITests(unittest.TestCase):
    def test_generation_revision_binding_and_idempotency(self):
        report = generate(ROOT)
        self.assertEqual(report["repository"], "axiom-llc/axiom-research")
        self.assertEqual(report["status"],
                         "NO_APPLICABLE_RULE" if APPLIED else "GENERATED")
        self.assertEqual(len(report["candidates"]), 0 if APPLIED else 1)
        self.assertFalse(report["mutation_authority"])
        self.assertEqual(propose(SOURCE, RULE, "a"*40),
                         propose(SOURCE, RULE, "a"*40))
        self.assertIsNone(propose(SOURCE.replace(RULE["before"], RULE["after"], 1),
                                  RULE, "a"*40))
        with self.assertRaises(GenerationError):
            generate(ROOT, "a"*40)

    def test_unsafe_path_and_ambiguous_source_rejected(self):
        for bad in ("../escape.py", "/etc/file.py", "tests/test_no.py"):
            with self.assertRaises(GenerationError):
                validate_rule({**RULE, "path": bad})
        with self.assertRaises(GenerationError):
            propose(SOURCE + RULE["before"], RULE, "a"*40)

    def test_semantics_original_and_candidate(self):
        a = load(SOURCE)
        b = load(SOURCE.replace(RULE["before"], RULE["after"], 1))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"q.json"
            path.write_text(json.dumps(fixture(25)))
            self.assertEqual(a(path), b(path))
            bad=fixture(3)
            bad["items"][0].pop("status")
            path.write_text(json.dumps(bad))
            with self.assertRaisesRegex(ValueError, "missing"):
                a(path)
            with self.assertRaisesRegex(ValueError, "missing"):
                b(path)

    def test_untracked_source_and_dirty_registry_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            registry = root / "rsi/generators.json"
            registry.parent.mkdir(parents=True)
            rule = {**RULE, "path": "candidate.py",
                    "before": "answer = 1\n", "after": "answer = 2\n"}
            registry.write_text(json.dumps({
                "schema": "axiom-native-rsi/v1",
                "repository": "axiom-llc/axiom-research",
                "rules": [rule],
            }))
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            for path in ("rsi/native.py", RULE["benchmark"], *RULE["tests"]):
                (root / path).write_bytes((ROOT / path).read_bytes())
            subprocess.run(["git", "add", "rsi"], cwd=root, check=True)
            commit = ["git", "-c", "user.name=CI",
                      "-c", "user.email=ci@example.invalid", "commit", "-qm"]
            subprocess.run([*commit, "registry"], cwd=root, check=True)
            source = root / "candidate.py"
            source.write_text("answer = 1\n")
            with self.assertRaises(GenerationError):
                generate(root)
            subprocess.run(["git", "add", "candidate.py"], cwd=root, check=True)
            subprocess.run([*commit, "source"], cwd=root, check=True)
            self.assertEqual(generate(root)["status"], "GENERATED")
            registry.write_text(registry.read_text().replace("answer = 2", "answer = 3"))
            with self.assertRaises(GenerationError):
                generate(root)

    def test_exhausted_registry_remains_read_only(self):
        from rsi.representative import workload
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            paths = ["rsi/native.py", "rsi/generators.json",
                     RULE["benchmark"], *RULE["tests"], RULE["path"]]
            for name in paths:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((ROOT / name).read_bytes())
            source = root / RULE["path"]
            source.write_text(SOURCE.replace(
                RULE["before"], RULE["after"], 1))
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Fixture",
                            "-c", "user.email=fixture@example.invalid",
                            "commit", "-qm", "applied fixture"],
                           cwd=root, check=True)
            self.assertEqual(generate(root)["status"], "NO_APPLICABLE_RULE")
            self.assertEqual(measure(root), {
                "schema": "axiom-native-rsi/benchmark-v1",
                "repository": "axiom-llc/axiom-research",
                "source_revision": generate(root)["source_revision"],
                "status": "NO_APPLICABLE_RULE",
                "promotion_authorized": False,
                "mutation_authority": False,
            })
            receipt = workload(root)
            self.assertEqual(receipt["status"], "NO_APPLICABLE_RULE")
            self.assertFalse(receipt["promotion_authorized"])
            self.assertEqual(receipt["candidate_count"], 0)

    def test_reject_noncanonical_dates_and_nonfinite_scores(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "queue.json"
            valid = fixture(1)
            path.write_text(json.dumps(valid))
            self.assertEqual(validate_queue(path)["items"], 1)
            for value in ("20261108", "2026-W45-7"):
                with self.subTest(created_at=value):
                    invalid = fixture(1)
                    invalid["items"][0]["created_at"] = value
                    path.write_text(json.dumps(invalid))
                    with self.assertRaisesRegex(ValueError, "created_at"):
                        validate_queue(path)
            for value in (float("nan"), float("inf"), float("-inf"), 10**400, -10**400):
                with self.subTest(value_score=str(value)):
                    invalid = fixture(1)
                    invalid["items"][0]["value_score"] = value
                    path.write_text(json.dumps(invalid))
                    with self.assertRaisesRegex(ValueError, "value_score"):
                        validate_queue(path)

    def test_measurement_contract(self):
        rows = [{"base": 2, "candidate": 1},
                {"base": 100, "candidate": 99},
                {"base": 3, "candidate": 101}] * 5
        result = summarize(rows, 10, "base", "candidate")
        self.assertEqual(result["paired_median_gain_ns_per_op"], 1)
        self.assertEqual(result["status"], "MIXED_OR_NONPOSITIVE")
        self.assertEqual(result["observed_volume"], 150)
        self.assertEqual(result["samples_ns_per_op"], rows)
        self.assertAlmostEqual(result["paired_relative_gain_percentage"], 1.0)
        for before, after, status in (
            (10, 9, "POSITIVE_MACHINE_MEASUREMENT"),
            (10, 10, "NONPOSITIVE_MEASUREMENT"),
            (10, 11, "NONPOSITIVE_MEASUREMENT"),
        ):
            evidence = summarize([{"before": before, "after": after}] * 11,
                                 10, "before", "after")
            self.assertEqual(evidence["status"], status)
            self.assertAlmostEqual(evidence["paired_relative_gain_percentage"],
                                   100 * (before - after) / before)
        self.assertAlmostEqual(result["gain_percentage"],
            100 * (3 - 99) / 3)
        for invalid in (True, 0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                summarize([{"base": invalid, "candidate": 1}]*11,
                          10, "base", "candidate")

    def test_git_patch_reversal_recovers_exact_bytes(self):
        patch=propose(SOURCE,RULE,"a"*40)["patch"]
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            file=root/RULE["path"]
            file.parent.mkdir(parents=True,exist_ok=True)
            file.write_text(SOURCE)
            subprocess.run(["git","init","-q"],cwd=root,check=True)
            initial=file.read_bytes()
            for args in (["git","apply","--check","-"],["git","apply","-"],
                         ["git","apply","-R","--check","-"],["git","apply","-R","-"]):
                subprocess.run(args,cwd=root,input=patch,text=True,check=True,
                               stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            self.assertEqual(file.read_bytes(),initial)


if __name__ == "__main__":
    unittest.main()
