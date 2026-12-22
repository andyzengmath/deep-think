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
from unittest import mock

SCRIPTS = Path(__file__).parents[1] / "scripts"
SPEC = importlib.util.spec_from_file_location(
    "native_research", SCRIPTS / "native_research.py"
)
native = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native)
# Setup imports its sibling recorders by name.
sys.path.insert(0, str(SCRIPTS))
SETUP_SPEC = importlib.util.spec_from_file_location(
    "machine_setup", SCRIPTS / "machine_setup.py"
)
machine_setup = importlib.util.module_from_spec(SETUP_SPEC)
SETUP_SPEC.loader.exec_module(machine_setup)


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


def ultra_catalog():
    """Copilot CLI on 22 December 2026: GPT-6.3 Astra and Claude Opus 5.6 and 5.5."""
    return catalog(
        [
            model(name, ["xhigh", "max"], context_tiers=["default", "long_context"])
            for name in ("gpt-6.3-astra", "claude-opus-5.6", "claude-opus-5.5")
        ]
    )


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

    def test_63_max_beats_older_ultra_and_unavailable_63_falls_back_to_62(self):
        models = [
            model("gpt-6-astra", ["ultra", "max"]),
            model("gpt-6.2-astra", ["ultra", "max"]),
            model("copilot/gpt-6.3-astra", ["xhigh", "max"]),
        ]
        choice = native.select_model(catalog(models))
        self.assertEqual(
            (choice["model"], choice["reasoning_effort"]),
            ("copilot/gpt-6.3-astra", "max"),
        )
        models[2]["available"] = False
        self.assertEqual(native.select_model(catalog(models))["model"], "gpt-6.2-astra")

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

    def test_ultra_gives_opus_exploration_and_astra_the_rest(self):
        def pick(profile, role, model_id=None):
            selected = native.select_model(
                ultra_catalog(), model_id, profile=profile, role=role
            )
            return (
                selected["model"],
                selected["reasoning_effort"],
                selected["context_tier"],
            )

        opus = ("claude-opus-5.6", "max", "long_context")
        astra = ("gpt-6.3-astra", "max", "long_context")
        for profile, role, model_id, expected in (
            ("ultra", "landscape", None, opus),
            ("ultra", "counterexample", None, opus),
            ("ultra", "construction", None, astra),
            ("ultra", "audit", "claude-opus-5.6", opus),
            ("ultra", "audit", "claude-opus-5.5", ("claude-opus-5.5",) + opus[1:]),
            ("ultra", "landscape", "gpt-6.3-astra", astra),
            ("max", "landscape", None, astra),
        ):
            with self.subTest(profile=profile, role=role, model_id=model_id):
                self.assertEqual(pick(profile, role, model_id), expected)
        with self.assertRaisesRegex(native.NativeResearchError, "Astra only"):
            pick("max", "audit", "claude-opus-5.6")

    def test_ultra_takes_the_newest_opus_and_5_5_only_without_it(self):
        models = [
            model("gpt-6.3-astra", ["max"]),
            model("claude-opus-5.5", ["max"]),
            model("claude-opus-5.6", ["max"]),
        ]
        self.assertEqual(
            native.select_model(catalog(models), profile="ultra", role="landscape")[
                "model"
            ],
            "claude-opus-5.6",
        )
        models[2]["available"] = False
        self.assertEqual(
            native.select_model(catalog(models), profile="ultra", role="landscape")[
                "model"
            ],
            "claude-opus-5.5",
        )

    def test_ultra_never_replaces_an_unoffered_opus(self):
        for models in (
            [model("gpt-6.3-astra", ["max"])],
            [model("gpt-6.3-astra", ["max"]), model("claude-opus-5.5", ["xhigh"])],
            [model("gpt-6.3-astra", ["max"]), model("claude-sonnet-5.5", ["max"])],
        ):
            with (
                self.subTest(models=models),
                self.assertRaisesRegex(native.NativeResearchError, "Claude Opus"),
            ):
                native.select_model(catalog(models), profile="ultra", role="landscape")
            self.assertEqual(
                native.select_model(catalog(models), profile="ultra")["model"],
                "gpt-6.3-astra",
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

    def test_journal_only_legacy_attempt_requires_explicit_migration(self):
        requests = self.root / self.project / "requests"
        requests.mkdir(parents=True)
        journal = requests / "journal.jsonl"
        original = b'{"event":"submission_unknown","response_id":null}\n'
        journal.write_bytes(original)
        state = native.status(root=self.root, project=self.project)
        self.assertTrue(state["legacy_requests_present"])
        self.assertFalse(state["legacy_state_present"])
        self.assertFalse(state["legacy_lock_present"])
        with self.assertRaisesRegex(native.NativeResearchError, "migration-note"):
            self.prepare(sources=[])
        request = self.prepare(
            migration_note="Authorized independent native action; original unknown job remains preserved."
        )
        self.assertTrue(Path(request["packet"]).exists())
        self.assertEqual(journal.read_bytes(), original)

    def test_failed_preparation_is_never_published_as_a_request(self):
        with (
            mock.patch.object(
                native, "_write_record", side_effect=OSError("Manifest write failed")
            ),
            self.assertRaisesRegex(OSError, "Manifest write failed"),
        ):
            self.prepare()
        self.assertEqual(
            native.status(root=self.root, project=self.project)["requests"], []
        )
        self.assertTrue(Path(self.prepare()["packet"]).exists())

    def test_partial_completion_write_can_be_retried_without_a_torn_receipt(self):
        request = self.prepare()
        real_open = Path.open

        class InterruptedWrite:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return self.stream.__exit__(*args)

            def write(self, data):
                self.stream.write(data[:12])
                self.stream.flush()
                raise OSError("Interrupted receipt write")

        def partial_open(path, mode="r", *args, **kwargs):
            stream = real_open(path, mode, *args, **kwargs)
            if mode == "xb" and (
                path.name == "completion.json"
                or path.name.startswith(".completion.json.")
            ):
                return InterruptedWrite(stream)
            return stream

        with (
            mock.patch.object(Path, "open", partial_open),
            self.assertRaisesRegex(OSError, "Interrupted receipt write"),
        ):
            self.deliver(request)
        self.assertFalse((self.paths(request) / "completion.json").exists())
        self.assertEqual(
            native.status(root=self.root, project=self.project)["requests"][0][
                "status"
            ],
            "launched",
        )
        self.assertEqual(self.deliver(request)["status"], "delivered")

    def test_atomic_install_does_not_replace_a_concurrently_created_artifact(self):
        path = self.root / "receipt.json"
        real_link = os.link

        def competing_link(source, destination):
            destination.write_bytes(b"other writer")
            return real_link(source, destination)

        with (
            mock.patch.object(native.os, "link", side_effect=competing_link),
            self.assertRaisesRegex(native.NativeResearchError, "different artifact"),
        ):
            native._write_once(path, b"this writer")
        self.assertEqual(path.read_bytes(), b"other writer")
        self.assertEqual(list(self.root.glob(".receipt.json.*.tmp")), [])

    def test_request_only_transfer_requires_history_or_an_explicit_checkpoint(self):
        first = self.prepare(prompt="A-REQUIRED-ORIGINAL-BODY")
        self.deliver(first)
        second = self.prepare(prompt="B-CURRENT-QUESTION")
        self.deliver(second)
        transferred_root = self.root / "transferred"
        destination = native._request_dir(
            transferred_root, self.project, second["request_id"]
        )
        shutil.copytree(self.paths(second), destination)
        with self.assertRaisesRegex(native.NativeResearchError, "visible history"):
            self.prepare(root=transferred_root, prompt="C-FOLLOW-UP")
        restored = native._request_dir(
            transferred_root, self.project, first["request_id"]
        )
        shutil.copytree(self.paths(first), restored)
        continuation = self.prepare(root=transferred_root, prompt="C-FOLLOW-UP")
        self.assertIn(
            "A-REQUIRED-ORIGINAL-BODY", Path(continuation["packet"]).read_text("utf-8")
        )

        checkpoint_root = self.root / "checkpoint-transfer"
        shutil.copytree(
            self.paths(second),
            native._request_dir(checkpoint_root, self.project, second["request_id"]),
        )
        checkpoint = self.prepare(
            root=checkpoint_root,
            context_mode="checkpoint",
            context_note="Explicit checked synopsis and full necessary source closure supplied.",
        )
        self.assertNotIn(
            "B-CURRENT-QUESTION", Path(checkpoint["packet"]).read_text("utf-8")
        )

    def test_completion_validates_the_same_handoff_snapshot_it_archives(self):
        request = self.prepare()
        native.attach(
            root=self.root,
            project=self.project,
            request_id=request["request_id"],
            agent_id="native-agent-1",
        )
        handoff = self.handoff(request)
        invalid = json.loads(handoff.read_bytes())
        invalid.update(delivery_status="running", read_complete=False)
        invalid_bytes = json.dumps(invalid).encode("utf-8")
        answer = self.root / "answer.md"
        answer.write_text("Complete visible answer.", encoding="utf-8")
        real_read = Path.read_bytes
        reads = []

        def changed_between_reads(path):
            if path.name == handoff.name:
                reads.append(path)
                if len(reads) == 1:
                    return invalid_bytes
            return real_read(path)

        with (
            mock.patch.object(Path, "read_bytes", changed_between_reads),
            self.assertRaisesRegex(native.NativeResearchError, "Incomplete"),
        ):
            native.complete(
                root=self.root,
                project=self.project,
                request_id=request["request_id"],
                answer_file=answer,
                handoff_file=handoff,
            )
        self.assertEqual(len(reads), 1)
        self.assertFalse((self.paths(request) / "completion.json").exists())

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

    def test_an_opus_delivery_must_be_observed_as_that_opus(self):
        request = self.prepare(
            catalog=ultra_catalog(), profile="ultra", role="landscape"
        )
        self.assertEqual(request["selection"]["model"], "claude-opus-5.6")
        for other in ("gpt-6.3-astra", "claude-opus-5.5"):
            with (
                self.subTest(observed=other),
                self.assertRaisesRegex(native.NativeResearchError, "differs"),
            ):
                self.deliver(request, observed_model=other)
        receipt = native.complete(
            root=self.root,
            project=self.project,
            request_id=request["request_id"],
            answer_file=self.root / "worker-answer.md",
            handoff_file=self.handoff(request, observed_model="claude-opus-5.6"),
        )
        self.assertEqual(receipt["observed_model"], "claude-opus-5.6")

    def open_wave(self, phase):
        return native.wave_open(
            root=self.root, project=self.project, action_id="audit-claim", phase=phase
        )

    def lane(self, wave, **kwargs):
        options = {
            "catalog": ultra_catalog(),
            "profile": "ultra",
            "action_id": wave["action_id"],
            "wave_id": wave["wave_id"],
        }
        options.update(kwargs)
        return self.prepare(**options)

    def freeze(self, wave, max_calls=4):
        return native.freeze_wave(
            root=self.root,
            project=self.project,
            wave_id=wave["wave_id"],
            max_calls=max_calls,
        )

    def wave_next(self):
        return native.status(root=self.root, project=self.project)["waves"][-1]["next"]

    def test_wave_lanes_are_frozen_under_a_ceiling_before_their_workers_start(self):
        claim = self.root / "claim.md"
        claim.write_text("The claim under attack.\n", encoding="utf-8")
        wave = self.open_wave("draft")
        lanes = [
            self.lane(wave, prompt="Strategy A."),
            self.lane(wave, prompt="Strategy B.", model_id="claude-opus-5.5"),
            self.lane(
                wave,
                prompt="Look for a counterexample.",
                role="counterexample",
                candidate_file=claim,
                context_mode="independent",
                context_note="Attack the frozen claim afresh.",
            ),
        ]
        with self.assertRaisesRegex(native.NativeResearchError, "freeze-wave"):
            native.attach(
                root=self.root,
                project=self.project,
                request_id=lanes[0]["request_id"],
                agent_id="agent-0",
            )
        with self.assertRaisesRegex(native.NativeResearchError, "max-calls 2"):
            self.freeze(wave, max_calls=2)
        frozen = self.freeze(wave, max_calls=3)
        self.assertEqual(
            [(lane["family"], lane["context_tier"]) for lane in frozen["lanes"]],
            [
                ("astra", "long_context"),
                ("opus", "long_context"),
                ("opus", "long_context"),
            ],
        )
        self.assertEqual(self.freeze(wave)["lanes"], frozen["lanes"])
        with self.assertRaisesRegex(native.NativeResearchError, "frozen"):
            self.lane(wave, prompt="A late lane.")
        self.assertEqual(self.wave_next(), "start or attach workers")
        for index, lane in enumerate(lanes):
            native.attach(
                root=self.root,
                project=self.project,
                request_id=lane["request_id"],
                agent_id=f"agent-{index}",
            )
        self.assertEqual(self.wave_next(), "complete")
        with self.assertRaisesRegex(native.NativeResearchError, "running"):
            self.open_wave("screen")
        answer = self.root / "worker-answer.md"
        answer.write_text("# Deep Think Result\n\nA lane's candidate.", "utf-8")
        for index, lane in enumerate(lanes):
            native.complete(
                root=self.root,
                project=self.project,
                request_id=lane["request_id"],
                answer_file=answer,
                handoff_file=self.handoff(lane, agent_id=f"agent-{index}"),
            )
        self.assertEqual(self.wave_next(), "assess")
        self.open_wave("screen")

    def test_reviews_of_one_candidate_need_the_candidate_and_two_families(self):
        candidate = self.root / "candidate.md"
        candidate.write_text("Candidate proof.\n", encoding="utf-8")
        wave = self.open_wave("screen")
        with self.assertRaisesRegex(native.NativeResearchError, "candidate-file"):
            self.lane(wave, role="audit")
        review = {
            "role": "audit",
            "candidate_file": candidate,
            "context_mode": "independent",
            "context_note": "Fresh review of the frozen candidate.",
        }
        for name in "AB":
            self.lane(wave, prompt=f"Audit {name}.", **review)
        with self.assertRaisesRegex(native.NativeResearchError, "two model families"):
            self.freeze(wave)
        self.lane(wave, prompt="Audit C.", model_id="claude-opus-5.5", **review)
        self.assertEqual(len(self.freeze(wave)["lanes"]), 3)

    def test_a_wave_takes_only_ultra_lanes_of_its_own_action(self):
        wave = self.open_wave("draft")
        for changes, message in (
            ({"profile": "max"}, "ultra"),
            ({"action_id": "another-action"}, "match"),
        ):
            with (
                self.subTest(changes=changes),
                self.assertRaisesRegex(native.NativeResearchError, message),
            ):
                self.lane(wave, **changes)
        self.lane(wave)
        with self.assertRaisesRegex(native.NativeResearchError, "Reconcile"):
            self.prepare(catalog=ultra_catalog())

    def test_a_native_wave_counts_the_calls_its_action_made_on_m365(self):
        folder = (
            self.root
            / self.project
            / "m365"
            / "requests"
            / "0b4cf3a2-5d2e-4c4a-9d55-3c1e1f0f1a01"
        )
        folder.mkdir(parents=True)
        native._write_record(folder / "request.json", {"action_id": "audit-claim"})
        (folder / "intent.json").write_text("{}", encoding="utf-8")
        wave = self.open_wave("draft")
        self.lane(wave)
        with self.assertRaisesRegex(native.NativeResearchError, "call 2"):
            self.freeze(wave, max_calls=1)
        self.freeze(wave, max_calls=2)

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

    def test_cli_opens_fills_and_freezes_a_native_wave(self):
        path = self.root / "catalog.json"
        path.write_text(json.dumps(ultra_catalog()), encoding="utf-8")
        place = ["--root", str(self.root), "--project", self.project]

        def run(*args):
            output = io.StringIO()
            self.assertEqual(native.main([*args, *place], stdout=output), 0)
            return json.loads(output.getvalue())

        note = "M365 sign-in expired; running natively."
        wave = run(
            "wave-open",
            "--action-id",
            "one",
            "--phase",
            "draft",
            "--fallback-note",
            note,
        )
        run(
            "prepare",
            "--catalog",
            str(path),
            "--profile",
            "ultra",
            "--role",
            "landscape",
            "--wave",
            wave["wave_id"],
            "--action-id",
            "one",
            "--prompt",
            "Map the approaches.",
            "--fallback-note",
            note,
        )
        frozen = run("freeze-wave", "--wave", wave["wave_id"], "--max-calls", "1")
        self.assertEqual(frozen["lanes"][0]["model"], "claude-opus-5.6")
        self.assertEqual(
            (wave["fallback_note"], run("status")["requests"][0]["fallback_note"]),
            (note, note),
        )


class MachineSetupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.config = Path(self.temporary.name) / "deep-think" / "config.json"
        self.error = machine_setup.records.NativeResearchError

    def test_native_setup_records_both_families_and_show_reads_them_back(self):
        before = machine_setup.show(config=self.config)
        self.assertEqual(
            (
                before["configured"],
                before["default_backend"],
                before["default_profile"],
            ),
            (False, "native", "max"),
        )
        machine_setup.setup(
            backend="native",
            profile="ultra",
            catalog=ultra_catalog(),
            config=self.config,
        )
        after = machine_setup.show(config=self.config)
        self.assertEqual(
            (after["default_backend"], after["default_profile"], after["m365"]),
            ("native", "ultra", None),
        )
        self.assertEqual(
            [
                (
                    after["native"][family]["model"],
                    after["native"][family]["context_tier"],
                )
                for family in ("astra", "second_family")
            ],
            [("gpt-6.3-astra", "long_context"), ("claude-opus-5.6", "long_context")],
        )

    def test_native_setup_needs_a_catalog_that_offers_what_the_profile_runs(self):
        astra_only = catalog([model("gpt-6.3-astra", ["max"])])
        for options in (
            {"profile": "ultra"},
            {"profile": "ultra", "catalog": astra_only},
        ):
            with self.subTest(options=options), self.assertRaises(self.error):
                machine_setup.setup(backend="native", config=self.config, **options)
        self.assertFalse(self.config.exists())
        chosen = machine_setup.setup(
            backend="native", profile="max", catalog=astra_only, config=self.config
        )
        self.assertIsNone(chosen["native"]["second_family"])

    def test_m365_setup_checks_the_live_catalog_without_a_model_call(self):
        live = {
            "chat": {
                "live": True,
                "models": [
                    {
                        "id": "claude-fable",
                        "offered": False,
                        "efforts": [],
                        "effort_control": "not_offered",
                    }
                ],
            },
            "runtime": {
                "live": True,
                "models": [
                    {"id": "gpt-6.3-astra", "efforts": ["xhigh", "max"]},
                    {"id": "opus-5.5", "efforts": ["xhigh", "max"]},
                    {"id": "opus-5.6", "efforts": ["xhigh", "max"]},
                ],
            },
        }
        calls = []

        class Client:
            def call(self, args, *, input_data=None):
                calls.append(list(args))
                return subprocess.CompletedProcess(
                    args, 0, json.dumps(live).encode(), b""
                )

        chosen = machine_setup.setup(
            backend="m365",
            profile="ultra",
            catalog=ultra_catalog(),
            config=self.config,
            client=Client(),
        )
        self.assertEqual(calls, [["models", "--live", "-o", "json", "--agent-mode"]])
        self.assertEqual(
            [
                (chosen["m365"][family]["model"], chosen["m365"][family]["backend"])
                for family in ("astra", "second_family")
            ],
            [("gpt-6.3-astra", "cowork"), ("opus-5.6", "cowork")],
        )
        self.assertEqual(
            (chosen["default_backend"], chosen["native"]["second_family"]["model"]),
            ("m365", "claude-opus-5.6"),
        )

    def test_the_entry_point_shows_this_machines_defaults(self):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "deep_think.py"),
                "setup",
                "--show",
                "--config",
                str(self.config),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(json.loads(result.stdout)["default_backend"], "native")


if __name__ == "__main__":
    unittest.main()
