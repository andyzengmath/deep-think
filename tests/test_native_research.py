import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).parents[1] / "scripts"
SPEC = importlib.util.spec_from_file_location(
    "native_research", SCRIPTS / "native_research.py"
)
native = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native)


def catalog(models=None):
    return {
        "host": "code",
        "source": "Test host capability catalog",
        "observed_at": "2026-11-29T16:00:00Z",
        "models": models
        if models is not None
        else [
            {
                "id": "undocked-byok/gpt-6-astra",
                "reasoning_efforts": ["high", "max"],
                "context_tiers": ["default", "long_context"],
            }
        ],
    }


def model(identifier, efforts, **kwargs):
    return {
        "id": identifier,
        "reasoning_efforts": efforts,
        "context_tiers": ["default"],
        **kwargs,
    }


class ModelSelectionTests(unittest.TestCase):
    def test_prefers_62_then_ultra_using_exact_advertised_id(self):
        choice = native.select_model(
            catalog(
                [
                    model("gpt-6-astra", ["ultra", "max"]),
                    model("native/gpt-6.2-astra", ["max", "ultra"]),
                ]
            )
        )
        self.assertEqual(choice["model"], "native/gpt-6.2-astra")
        self.assertEqual(choice["reasoning_effort"], "ultra")

    def test_62_max_beats_6_ultra_and_unavailable_62_is_skipped(self):
        models = [
            model("gpt-6-astra", ["max", "ultra"]),
            model("gpt-62-astra", ["max"]),
        ]
        self.assertEqual(native.select_model(catalog(models))["model"], "gpt-62-astra")
        models[1]["available"] = False
        self.assertEqual(native.select_model(catalog(models))["model"], "gpt-6-astra")

    def test_current_native_settings_and_no_cross_family_fallback(self):
        selected = native.select_model(catalog())
        self.assertEqual(
            (selected["reasoning_effort"], selected["context_tier"]),
            ("max", "long_context"),
        )
        for models in (
            [model("gpt-6.1-sol", ["max"])],
            [model("gpt-6-astra", ["xhigh"])],
            [],
        ):
            with (
                self.subTest(models=models),
                self.assertRaises(native.NativeResearchError),
            ):
                native.select_model(catalog(models))

    def test_ambiguous_provider_ids_require_explicit_selection(self):
        models = [model("one/gpt-6-astra", ["max"]), model("two/gpt-6-astra", ["max"])]
        with self.assertRaisesRegex(native.NativeResearchError, "Multiple"):
            native.select_model(catalog(models))
        self.assertEqual(
            native.select_model(catalog(models), "two/gpt-6-astra")["model"],
            "two/gpt-6-astra",
        )


class NativeRecordsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.project = "native-test"
        self.source = self.root / "source.txt"
        self.source.write_bytes("Full source: α\r\nlast line.\n".encode())

    def prepare(self, **kwargs):
        options = {
            "root": self.root,
            "project": self.project,
            "catalog": catalog(),
            "prompt": "Audit the exact claim.",
            "action_id": "audit-claim",
            "sources": [self.source],
        }
        options.update(kwargs)
        return native.prepare(**options)

    def paths(self, request):
        return Path(request["request_dir"])

    def handoff(self, request, **kwargs):
        data = {
            "request_id": request["request_id"],
            "packet_sha256": request["packet_sha256"],
            "agent_id": "native-agent-1",
            "delivery_status": "completed",
            "read_complete": True,
            "context_loss": False,
            "observed_model": None,
            "observed_effort": None,
            "usage": None,
        }
        data.update(kwargs)
        path = self.root / "worker-handoff.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def deliver(self, request, **handoff):
        native.attach(
            root=self.root,
            project=self.project,
            request_id=request["request_id"],
            agent_id="native-agent-1",
        )
        answer = self.root / "worker-answer.md"
        answer.write_text(
            "# Deep Think Result\n\nA scoped candidate, not an accepted theorem.",
            encoding="utf-8",
        )
        return native.complete(
            root=self.root,
            project=self.project,
            request_id=request["request_id"],
            answer_file=answer,
            handoff_file=self.handoff(request, **handoff),
        )

    def test_freezes_full_utf8_sources_and_continues_visible_history(self):
        first = self.prepare()
        self.assertEqual(
            (self.paths(first) / "sources" / "S0001.txt").read_bytes(),
            self.source.read_bytes(),
        )
        result = self.deliver(first)
        self.assertEqual(result["mathematical_acceptance"], "not_assessed")
        self.assertIsNone(result["usage"])
        self.source.write_text(
            "New source, no mutation of the old source.", encoding="utf-8"
        )
        second = self.prepare(prompt="Check the remaining gap.")
        packet = Path(second["packet"]).read_text("utf-8")
        self.assertIn("Full source: α", packet)
        self.assertIn("A scoped candidate", packet)
        self.assertIn("New source", packet)

    def test_pending_launch_gap_blocks_duplicate_and_status_does_not_claim_liveness(
        self,
    ):
        first = self.prepare()
        state = native.status(root=self.root, project=self.project)
        self.assertEqual(state["requests"][0]["status"], "prepared_or_launch_unknown")
        with self.assertRaisesRegex(native.NativeResearchError, "Reconcile"):
            self.prepare()
        native.attach(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            agent_id="id-1",
        )
        with self.assertRaisesRegex(native.NativeResearchError, "another native agent"):
            native.attach(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                agent_id="id-2",
            )

    def test_independent_action_needs_explicit_scope_and_does_not_inherit_verdict(self):
        first = self.prepare()
        self.deliver(first)
        with self.assertRaisesRegex(native.NativeResearchError, "context note"):
            self.prepare(context_mode="independent")
        second = self.prepare(
            action_id="fresh-audit",
            context_mode="independent",
            context_note="Fresh audit of the frozen proof, without prior verdicts.",
        )
        self.assertNotIn(
            "A scoped candidate", Path(second["packet"]).read_text("utf-8")
        )
        with self.assertRaisesRegex(native.NativeResearchError, "Reconcile"):
            self.prepare(
                action_id="fresh-audit",
                context_mode="independent",
                context_note="Duplicate.",
            )

    def test_explicit_checkpoint_is_the_boundary_for_later_continuation(self):
        first = self.prepare(prompt="OLDER-PROMPT")
        self.deliver(first)
        checkpoint = self.prepare(
            prompt="CHECKPOINT-PROMPT",
            context_mode="checkpoint",
            context_note="Complete checked synopsis and necessary source closure supplied.",
        )
        self.deliver(checkpoint)
        next_request = self.prepare(prompt="NEXT-PROMPT")
        packet = Path(next_request["packet"]).read_text("utf-8")
        self.assertNotIn("OLDER-PROMPT", packet)
        self.assertIn("CHECKPOINT-PROMPT", packet)
        self.assertTrue(Path(first["packet"]).exists())

    def test_source_packet_and_receipt_tampering_fail_closed(self):
        first = self.prepare()
        (self.paths(first) / "packet.md").write_text("truncated", encoding="utf-8")
        with self.assertRaisesRegex(native.NativeResearchError, "checksum"):
            native.status(root=self.root, project=self.project)

    def test_packet_size_guard_rejects_without_truncating_or_creating_request(self):
        with self.assertRaisesRegex(native.NativeResearchError, "do not truncate"):
            self.prepare(max_packet_bytes=10)
        self.assertEqual(
            native.status(root=self.root, project=self.project)["requests"], []
        )

    @unittest.skipUnless(os.name == "nt", "Windows extended-length paths")
    def test_long_windows_record_paths_work_without_changing_machine_settings(self):
        long_root = self.root / ("long-root-" * 12) / ("long-child-" * 10)
        first = self.prepare(root=long_root)
        self.addCleanup(
            shutil.rmtree, native._absolute_path(self.root / ("long-root-" * 12))
        )
        self.assertGreater(len(first["packet"]), 260)
        self.assertTrue(Path(first["packet"]).is_file())
        self.assertEqual(
            len(native.status(root=long_root, project=self.project)["requests"]), 1
        )

    def test_legacy_state_and_lock_are_preserved_and_migration_is_explicit(self):
        old = self.root / self.project
        old.mkdir()
        (old / "state.json").write_bytes(b"untouched legacy state")
        (old / ".deep-think.lock").write_bytes(b"unreconciled old lock")
        with self.assertRaisesRegex(native.NativeResearchError, "migration-note"):
            self.prepare()
        first = self.prepare(
            migration_note="Authorized independent native action; old job remains unknown."
        )
        self.assertTrue(Path(first["packet"]).exists())
        self.assertEqual((old / "state.json").read_bytes(), b"untouched legacy state")
        self.assertEqual(
            (old / ".deep-think.lock").read_bytes(), b"unreconciled old lock"
        )

    def test_unknown_context_incomplete_delivery_and_wrong_identity_are_rejected(self):
        first = self.prepare()
        for patch in (
            {"context_loss": None},
            {"context_loss": True},
            {"read_complete": False},
            {"delivery_status": "running"},
            {"request_id": "wrong"},
            {"agent_id": "wrong"},
            {"observed_model": "gpt-6.1-sol"},
            {"observed_effort": "high"},
            {"observed_model": "other-provider/gpt-6-astra"},
            {"usage": {"input_tokens": -1}},
        ):
            with (
                self.subTest(patch=patch),
                self.assertRaises(native.NativeResearchError),
            ):
                self.deliver(first, **patch)
        self.assertFalse((self.paths(first) / "completion.json").exists())
        self.deliver(
            first,
            observed_model="gpt-6-astra",
            observed_effort="max",
            usage={"input_tokens": 15, "reasoning_tokens": None},
        )

    def test_completion_is_idempotent_but_cannot_replace_the_answer(self):
        first = self.prepare()
        original = self.deliver(first)
        self.assertEqual(self.deliver(first), original)
        answer = self.root / "changed.md"
        answer.write_text("Different answer.", encoding="utf-8")
        with self.assertRaisesRegex(native.NativeResearchError, "different completion"):
            native.complete(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                answer_file=answer,
                handoff_file=self.handoff(first),
            )

    def test_terminal_failure_is_evidenced_and_not_a_mathematical_verdict(self):
        first = self.prepare()
        evidence = self.root / "error.txt"
        evidence.write_text(
            "Host reported context loss and terminal cancellation.", encoding="utf-8"
        )
        receipt = native.record_failure(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            outcome="context_lost",
            reason="Native terminal result reconciled.",
            evidence_file=evidence,
        )
        self.assertIsNone(receipt["mathematical_verdict"])
        self.assertEqual(
            native.status(root=self.root, project=self.project)["requests"][0][
                "status"
            ],
            "context_lost",
        )
        self.prepare(action_id="recovered-audit")

    def test_current_entrypoint_defaults_to_native_and_azure_requires_opt_in(self):
        entry = SCRIPTS / "deep_think.py"
        result = subprocess.run(
            [sys.executable, str(entry), "--help"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("never calls a model", " ".join(result.stdout.split()))
        result = subprocess.run(
            [sys.executable, str(entry), "ask", "--project", "test"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("authentication", result.stderr.lower())
        result = subprocess.run(
            [sys.executable, str(entry), "azure", "--help"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Azure OpenAI", " ".join(result.stdout.split()))

    def test_cli_writes_explicit_prepared_not_a_fake_research_answer(self):
        path = self.root / "catalog.json"
        path.write_text(json.dumps(catalog()), encoding="utf-8")
        output = io.StringIO()
        code = native.main(
            [
                "prepare",
                "--catalog",
                str(path),
                "--root",
                str(self.root),
                "--project",
                self.project,
                "--action-id",
                "one",
                "--prompt",
                "A test.",
            ],
            stdout=output,
        )
        self.assertEqual(code, 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "prepared")
        self.assertFalse(result["inference_started_by_recorder"])


if __name__ == "__main__":
    unittest.main()
