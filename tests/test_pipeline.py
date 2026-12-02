import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import advisor
import main


class PipelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name)

    def build(self, scenario="boundary", **kwargs):
        return main.build(self.output, main.ROOT / "examples/handoff.json", scenario, **kwargs)

    def test_boundary_diagnosis_repair_and_manual_package(self):
        run, trace = self.build()
        bad, good = trace["attempts"]
        self.assertEqual(bad["examples"], [{"bytes": 8192, "expected": 8192, "actual": 0}])
        self.assertEqual(bad["decision"], "include_limit")
        self.assertEqual((good["stage"], good["patterns"]), ("pass", 8196))
        self.assertEqual(trace["selected_from"], "attempt-2")
        self.assertFalse((run / "approved-dma-sim.tar.gz").exists())
        with tarfile.open(main.approve(run, trace["sha256"])) as archive:
            self.assertEqual(archive.extractfile("selected.bin").read(), (run / "selected.bin").read_bytes())

    def test_good_candidate_takes_one_attempt(self):
        run, trace = self.build("clean")
        self.assertEqual(trace["status"], "ready_for_review")
        self.assertEqual(len(trace["attempts"]), 1)
        self.assertIn("8192", (run / "candidate.patch").read_text())

    def test_compile_failure_restores_verified_baseline(self):
        run, trace = self.build("compile-error")
        self.assertEqual(trace["status"], "rolled_back")
        self.assertEqual(trace["attempts"][0]["stage"], "compile")
        self.assertIn("missing_symbol", (run / "attempt-1/compiler.log").read_text())
        self.assertEqual(main.checksum(run / "baseline/dma-sim"), trace["sha256"])
        values = subprocess.check_output([run / "selected.bin"], input="4096\n4097\n", text=True)
        self.assertEqual(values.splitlines(), ["4096", "0"])
        with self.assertRaisesRegex(ValueError, "only a passing"):
            main.approve(run, trace["sha256"])

    def test_no_retry_returns_baseline(self):
        _, trace = self.build(retry=False)
        self.assertEqual(trace["selected_from"], "baseline")
        self.assertEqual(len(trace["attempts"]), 1)

    def test_digest_rejects_tampered_candidate(self):
        run, trace = self.build("clean")
        (run / "selected.bin").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "digest"):
            main.approve(run, trace["sha256"])

    def test_bad_model_response_goes_to_review(self):
        sdk = MagicMock()
        client = sdk.OpenAI.return_value.__enter__.return_value
        client.responses.create.return_value.status = "completed"
        client.responses.create.return_value.output_text = '{"action":"unknown"}'
        with patch.dict("sys.modules", {"openai": sdk}), patch.dict("os.environ", {"OPENAI_API_KEY": "test-only"}):
            _, trace = self.build(model="demo-model")
        self.assertIn("advisor_error", trace["attempts"][0])
        self.assertEqual(trace["status"], "rolled_back")

    def test_supported_model_decision(self):
        evidence = {"stage": "test", "mismatch_count": 1,
                    "examples": [{"bytes": 8, "expected": 8, "actual": 0}]}
        sdk = MagicMock()
        client = sdk.OpenAI.return_value.__enter__.return_value
        client.responses.create.return_value.status = "completed"
        client.responses.create.return_value.output_text = '{"action":"include_limit"}'
        with patch.dict("sys.modules", {"openai": sdk}), patch.dict("os.environ", {"OPENAI_API_KEY": "test-only"}):
            self.assertEqual(advisor.propose(evidence, 8, "demo-model"), "include_limit")
        request = client.responses.create.call_args.kwargs
        self.assertEqual(request["model"], "demo-model")
        self.assertEqual(json.loads(request["input"]), {"target_bytes": 8, "probe_result": evidence})


if __name__ == "__main__":
    unittest.main()
