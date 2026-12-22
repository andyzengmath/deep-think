import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
BACKEND = SCRIPTS / "m365_research.py"
if BACKEND.exists():
    spec = importlib.util.spec_from_file_location("m365_research", BACKEND)
    m365 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m365)
else:
    m365 = None


FABLE_CHAT = {
    "id": "claude-fable",
    "window": 640000,
    "credits": True,
    "allowance": None,
    "efforts": [],
    "effort_control": "unexposed",
}
ASTRA_63_CHAT = {
    "id": "gpt-6.3-astra",
    "window": 272000,
    "credits": True,
    "allowance": None,
    "efforts": ["low", "medium", "high", "xhigh", "max"],
    "effort_control": "thinking_level",
}
FABLE_MAX_CHAT = {
    **FABLE_CHAT,
    "efforts": ["low", "medium", "high", "xhigh", "max"],
    "effort_control": "thinking_level",
}


def catalog(runtime=None, chat=None, chat_live=True):
    chat_section = {"models": chat if chat is not None else [FABLE_CHAT]}
    if chat_live is not None:
        chat_section["live"] = chat_live
    return {
        "observed_at": "2026-12-07T05:00:00+00:00",
        "source": "m365-copilot-api models --live -o json",
        "chat": chat_section,
        "runtime": {
            "live": True,
            "models": runtime
            if runtime is not None
            else [
                {
                    "id": "gpt-6.2-astra",
                    "efforts": ["low", "medium", "high", "xhigh", "max"],
                    "provider": "openai",
                    "credit_multiplier": 1,
                    "fast": False,
                }
            ],
        },
    }


class Client:
    def __init__(
        self,
        request=None,
        *,
        lost=False,
        malformed=False,
        review=None,
        cleanup_response=None,
        finish_reason="stop",
        on_models=None,
        launch_error=None,
        launch_timeout=False,
    ):
        self.request = request
        self.lost = lost
        self.malformed = malformed
        self.review = review
        self.cleanup_response = cleanup_response
        self.finish_reason = finish_reason
        self.on_models = on_models
        self.launch_error = launch_error
        self.launch_timeout = launch_timeout
        self.catalog = catalog()
        self.usage = {
            "commands": [
                {
                    "name": "agent run",
                    "flags": [
                        {"name": "--strict-selection"},
                        {"name": "--verbatim-stdin"},
                    ],
                },
                {"name": "agent status", "flags": [{"name": "--message-id"}]},
                {"name": "generate", "flags": [{"name": "--verbatim-stdin"}]},
            ]
        }
        self.calls = []

    def delivery(self):
        report = {
            "request_id": self.request["request_id"],
            "packet_sha256": self.request["packet_sha256"],
            "read_complete": True,
            "context_loss": self.lost,
            "source_ids": self.request["source_ids"],
        }
        if self.review is not None:
            report["review"] = self.review
        return (
            "# Deep Think Result\n\nA candidate, not an accepted theorem.\n\n## Delivery report\n```json\n"
            + json.dumps(report)
            + "\n```\n"
        )

    def call(self, args, *, input_data=None):
        self.calls.append((list(args), input_data))
        returncode = 0
        if self.launch_timeout and args[0] == "generate":
            # Killed at the local timeout: a Chat reply is printed only when the turn ends.
            raise subprocess.TimeoutExpired(args, 1800, output=b"", stderr=b"")
        if self.launch_error and (
            args[0] == "generate" or args[:2] == ["agent", "run"]
        ):
            code, error = self.launch_error
            return subprocess.CompletedProcess(
                args, code, b"", json.dumps(error).encode("utf-8")
            )
        if args[0] == "--usage":
            value = self.usage
        elif args[0] == "models":
            if self.on_models:
                self.on_models()
            value = self.catalog
        elif args[:2] == ["agent", "run"]:
            value = (
                {}
                if self.malformed
                else {
                    "id": "11111111-2222-4333-8444-555555555555",
                    "message_id": "message-1",
                    "backend": "cowork",
                    "model": "gpt-6.2-astra",
                    "effort": "max",
                    "status": "queued",
                }
            )
        elif args[0] == "generate":
            value = {
                "backend": "chat",
                "model": args[args.index("-m") + 1],
                "text": self.delivery(),
                "finish_reason": self.finish_reason,
                "usage": {"prompt_tokens": 200, "completion_tokens": 50},
            }
        elif args[:2] == ["agent", "status"]:
            value = {
                "id": "11111111-2222-4333-8444-555555555555",
                "message_id": "message-1",
                "backend": "cowork",
                "status": "completed",
                "text": self.delivery(),
                "model": None,
                "effort": None,
                "task_model": "gpt-6.2-astra",
                "task_effort": "max",
                "credits": 2.5,
                "task_credits": 2.5,
            }
        elif args[:2] == ["agent", "delete"]:
            returncode, value = self.cleanup_response or (
                0,
                {"deleted": [args[2]], "missing": [], "files_deleted": []},
            )
        else:
            raise AssertionError(f"Unexpected CLI call: {args}")
        return subprocess.CompletedProcess(
            args, returncode, json.dumps(value).encode("utf-8"), b""
        )

    @property
    def dispatches(self):
        return [
            call
            for call in self.calls
            if call[0][0] == "generate" or call[0][:2] == ["agent", "run"]
        ]


WAVE_CATALOG = catalog(chat=[FABLE_MAX_CHAT, ASTRA_63_CHAT])


class LaneClient(Client):
    """Answers each Chat lane for its own request, and records how many ran at once."""

    def __init__(
        self, prepared=(), *, throttle_first=0, throttle_code="m365_throttled", hold=0.3
    ):
        super().__init__()
        self.catalog = WAVE_CATALOG
        self.prepared = {lane["request_id"]: lane for lane in prepared}
        self.throttle_first = throttle_first
        self.throttle_code = throttle_code
        self.hold = hold
        self.lock = threading.Lock()
        self.active = self.peak = self.generated = 0

    def call(self, args, *, input_data=None):
        if args[0] != "generate":
            return super().call(args, input_data=input_data)
        self.calls.append((list(args), input_data))
        with self.lock:
            self.generated += 1
            throttled = self.generated <= self.throttle_first
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            time.sleep(self.hold)
            if throttled:
                error = {
                    "kind": "api",
                    "status": 429,
                    "code": self.throttle_code,
                    "retry_after": 60,
                }
                return subprocess.CompletedProcess(
                    args, 1, b"", json.dumps(error).encode("utf-8")
                )
            request_id = re.search(
                r"request_id=([0-9a-f-]{36})", input_data.decode("utf-8")
            ).group(1)
            lane = self.prepared[request_id]
            report = {
                "request_id": request_id,
                "packet_sha256": lane["packet_sha256"],
                "read_complete": True,
                "context_loss": False,
                "source_ids": lane["source_ids"],
            }
            value = {
                "backend": "chat",
                "model": args[args.index("-m") + 1],
                "text": "# Lane result\n\n## Delivery report\n```json\n"
                + json.dumps(report)
                + "\n```\n",
                "finish_reason": "stop",
                "usage": {"prompt_tokens": 200, "completion_tokens": 50},
            }
            return subprocess.CompletedProcess(
                args, 0, json.dumps(value).encode("utf-8"), b""
            )
        finally:
            with self.lock:
                self.active -= 1


class M365Tests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(m365, "The opt-in M365 backend is not implemented.")
        # A developer's own M365_* settings mustn't decide these tests.
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        for name in m365.CHAT_ROUTING_ENV:
            os.environ.pop(name, None)
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.project = "m365-test"
        self.source = self.root / "proof.txt"
        self.source.write_bytes(
            "Complete source \u03b1\r\nlast line.\n".encode("utf-8")
        )

    def prepare(self, **changes):
        values = {
            "root": self.root,
            "project": self.project,
            "catalog": catalog(),
            "prompt": "Execute one bounded role.",
            "action_id": "root-bridge",
            "role": "construction",
            "profile": "ultra",
            "sources": [self.source],
        }
        values.update(changes)
        return m365.prepare(**values)

    def deliver(self, request, client=None):
        client = client or Client(request)
        m365.launch(
            root=self.root,
            project=self.project,
            request_id=request["request_id"],
            authorized=True,
            client=client,
        )
        result = m365.collect(
            root=self.root,
            project=self.project,
            request_id=request["request_id"],
            client=client,
        )
        return result, client

    def assessment(self, request, *, disposition="continue"):
        value = {
            "request_id": request["request_id"],
            "disposition": disposition,
            "rationale": "Coordinator checked the exact argument and its remaining obligations.",
        }
        if request.get("candidate_sha256"):
            value["candidate_sha256"] = request["candidate_sha256"]
        path = self.root / "assessment.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def review(self, request, *, grade="no_defects", gaps=None):
        return {
            "candidate_sha256": request["candidate_sha256"],
            "scopes": [
                {
                    "id": "SCOPE-1",
                    "grade": grade,
                    "summary": "Checked the precise claim and required source applications.",
                }
            ],
            "critical_errors": [],
            "gaps": gaps or [],
        }

    def test_profiles_select_actual_routes_without_inventing_fable_effort(self):
        fable = m365.select_model(catalog(), profile="ultra", role="landscape")
        self.assertEqual(
            (fable["backend"], fable["model"], fable["reasoning_effort"]),
            ("chat", "claude-fable", None),
        )
        self.assertEqual(fable["effort_control"], "unexposed")
        strict = m365.select_model(catalog(), profile="max", role="landscape")
        self.assertEqual(
            (strict["backend"], strict["model"], strict["reasoning_effort"]),
            ("cowork", "gpt-6.2-astra", "max"),
        )
        self.assertIsNone(strict["context_tier"])
        future = catalog(
            [
                {"id": "gpt-6.2-astra", "efforts": ["max"]},
                {"id": "fable-5.2", "efforts": ["xhigh", "max"]},
            ]
        )
        self.assertEqual(
            m365.select_model(future, profile="ultra", role="counterexample")["model"],
            "fable-5.2",
        )

    def test_astra_roles_prefer_63_and_fall_back_only_when_it_is_unavailable(self):
        runtime = [
            {"id": "gpt-6.2-astra", "efforts": ["xhigh", "max"]},
            {"id": "gpt-6.3-astra", "efforts": ["xhigh", "max"]},
        ]
        for profile, role in (
            ("max", "landscape"),
            ("ultra", "construction"),
            ("ultra", "audit"),
        ):
            with self.subTest(profile=profile, role=role):
                self.assertEqual(
                    m365.select_model(catalog(runtime), profile=profile, role=role)[
                        "model"
                    ],
                    "gpt-6.3-astra",
                )
        runtime[1]["available"] = False
        self.assertEqual(
            m365.select_model(catalog(runtime), profile="max", role="audit")["model"],
            "gpt-6.2-astra",
        )

    def test_chat_astra_needs_an_advertised_max_control_and_cowork_wins_a_tie(self):
        runtime = [{"id": "gpt-6.2-astra", "efforts": ["xhigh", "max"]}]
        chat = [FABLE_CHAT, ASTRA_63_CHAT]
        selected = m365.select_model(
            catalog(runtime, chat), profile="max", role="audit"
        )
        self.assertEqual(
            (
                selected["backend"],
                selected["model"],
                selected["reasoning_effort"],
                selected["effort_control"],
            ),
            ("chat", "gpt-6.3-astra", "max", "thinking_level"),
        )
        for hidden in (
            {**ASTRA_63_CHAT, "efforts": [], "effort_control": "unexposed"},
            {**ASTRA_63_CHAT, "effort_control": "unexposed"},
            {**ASTRA_63_CHAT, "effort_control": "not_offered"},
            {**ASTRA_63_CHAT, "offered": False},
            {**ASTRA_63_CHAT, "efforts": ["low", "xhigh"]},
            {**ASTRA_63_CHAT, "available": False},
        ):
            with self.subTest(hidden=hidden):
                self.assertEqual(
                    m365.select_model(
                        catalog(runtime, [FABLE_CHAT, hidden]),
                        profile="max",
                        role="audit",
                    )["model"],
                    "gpt-6.2-astra",
                )
        for chat_live in (False, None):
            with self.subTest(chat_live=chat_live):
                self.assertEqual(
                    m365.select_model(
                        catalog(runtime, chat, chat_live=chat_live),
                        profile="max",
                        role="audit",
                    )["model"],
                    "gpt-6.2-astra",
                )
        both = catalog(runtime + [{"id": "gpt-6.3-astra", "efforts": ["max"]}], chat)
        self.assertEqual(
            m365.select_model(both, profile="ultra", role="repair")["backend"],
            "cowork",
        )
        advisory = m365.select_model(
            catalog(runtime, chat), profile="ultra", role="landscape"
        )
        self.assertEqual(
            (advisory["model"], advisory["reasoning_effort"]), ("claude-fable", None)
        )

    def test_fable_chat_requests_max_only_when_the_live_selector_offers_it(self):
        fable_max = catalog(chat=[FABLE_MAX_CHAT])
        offered = m365.select_model(fable_max, profile="ultra", role="counterexample")
        self.assertEqual(
            (
                offered["backend"],
                offered["model"],
                offered["reasoning_effort"],
                offered["effort_control"],
            ),
            ("chat", "claude-fable", "max", "thinking_level"),
        )
        for chat_live in (False, None):
            with self.subTest(chat_live=chat_live):
                unverified = m365.select_model(
                    catalog(chat=[FABLE_MAX_CHAT], chat_live=chat_live),
                    profile="ultra",
                    role="counterexample",
                )
                # No effort is requested, and the catalog's control is kept as it says.
                self.assertEqual(
                    (unverified["reasoning_effort"], unverified["effort_control"]),
                    (None, "thinking_level"),
                )
        below_max = {
            **FABLE_MAX_CHAT,
            "efforts": ["low", "medium", "high"],
            "offered": True,
        }
        default_level = m365.select_model(
            catalog(chat=[below_max]), profile="ultra", role="counterexample"
        )
        self.assertEqual(
            (default_level["reasoning_effort"], default_level["effort_control"]),
            (None, "thinking_level"),
        )
        first = self.prepare(catalog=fable_max, role="landscape")
        client = Client(first)
        client.catalog = fable_max
        result, client = self.deliver(first, client)
        args = client.dispatches[0][0]
        self.assertEqual(args[args.index("--effort") + 1], "max")
        self.assertIn("--strict-selection", args)
        self.assertEqual(result["status"], "delivered")
        self.assertIsNone(result["observed_effort"])

    def test_fable_chat_refuses_where_the_live_selector_does_not_offer_fable(self):
        absent = {**FABLE_CHAT, "effort_control": "not_offered", "offered": False}
        with self.assertRaisesRegex(m365.M365ResearchError, "doesn't offer Fable"):
            m365.select_model(catalog(chat=[absent]), profile="ultra", role="landscape")
        # Without a live selector nothing says so, and the route stays as it was.
        unverified = m365.select_model(
            catalog(chat=[absent], chat_live=False),
            profile="ultra",
            role="landscape",
        )
        self.assertEqual(
            (unverified["model"], unverified["reasoning_effort"]),
            ("claude-fable", None),
        )
        runtime = [
            {"id": "gpt-6.2-astra", "efforts": ["max"]},
            {"id": "fable-5.2", "efforts": ["max"]},
        ]
        self.assertEqual(
            m365.select_model(
                catalog(runtime, [absent]), profile="ultra", role="landscape"
            )["model"],
            "fable-5.2",
        )

    def test_fable_offer_gone_by_launch_stops_before_intent(self):
        fable_max = catalog(chat=[{**FABLE_MAX_CHAT, "offered": True}])
        first = self.prepare(catalog=fable_max, role="landscape")
        client = Client(first)
        client.catalog = catalog(
            chat=[{**FABLE_CHAT, "effort_control": "not_offered", "offered": False}]
        )
        with self.assertRaisesRegex(m365.M365ResearchError, "doesn't offer Fable"):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        self.assertEqual(client.dispatches, [])
        self.assertFalse((Path(first["request_dir"]) / "intent.json").exists())

    def test_an_unreadable_selector_does_not_settle_on_an_older_astra(self):
        runtime = [{"id": "gpt-6.2-astra", "efforts": ["xhigh", "max"]}]
        unread = {**ASTRA_63_CHAT, "efforts": [], "effort_control": "unverified"}
        unreadable = catalog(runtime, [FABLE_CHAT, unread], chat_live=False)
        with self.assertRaisesRegex(m365.M365ResearchError, "couldn't be read"):
            m365.select_model(unreadable, profile="max", role="audit")
        pinned = m365.select_model(
            unreadable, profile="max", role="audit", model_id="gpt-6.2-astra"
        )
        self.assertEqual(
            (pinned["backend"], pinned["model"]), ("cowork", "gpt-6.2-astra")
        )

    def test_missing_live_catalog_and_lower_astra_effort_fail_closed(self):
        for value in (
            catalog([{"id": "gpt-6.2-astra", "efforts": ["xhigh"]}]),
            catalog([{"id": "opus-5.5", "efforts": ["max"]}]),
            {**catalog(), "runtime": {"live": False, "models": []}},
        ):
            with self.subTest(value=value), self.assertRaises(m365.M365ResearchError):
                m365.select_model(value, profile="max", role="audit")

    def test_preparation_freezes_complete_bytes_and_leaves_native_records_untouched(
        self,
    ):
        native_dir = self.root / self.project / "native"
        native_dir.mkdir(parents=True)
        (native_dir / "untouched.txt").write_bytes(b"original")
        first = self.prepare(
            migration_note="Authorized independent backend; native records preserved."
        )
        folder = Path(first["request_dir"])
        self.assertEqual(
            (folder / "sources" / "S0001.txt").read_bytes(), self.source.read_bytes()
        )
        self.assertIn(
            "Complete source \u03b1", Path(first["packet"]).read_text("utf-8")
        )
        self.assertEqual((native_dir / "untouched.txt").read_bytes(), b"original")
        self.assertFalse(first["inference_started_by_recorder"])
        self.assertEqual(
            m365.status(root=self.root, project=self.project)["requests"][0]["status"],
            "prepared",
        )

    def test_byte_guard_rejects_the_whole_transmitted_input_without_creating_a_request(
        self,
    ):
        with self.assertRaisesRegex(m365.M365ResearchError, "do not truncate"):
            self.prepare(max_packet_bytes=10)
        self.assertEqual(
            m365.status(root=self.root, project=self.project)["requests"], []
        )

    def test_fresh_audits_require_candidate_scope_and_full_independent_context(self):
        for changes in (
            {"role": "audit"},
            {"role": "audit", "candidate_file": self.source, "scopes": ["SCOPE-1"]},
            {
                "role": "audit",
                "candidate_file": self.source,
                "scopes": ["SCOPE-1"],
                "context_mode": "independent",
            },
        ):
            with (
                self.subTest(changes=changes),
                self.assertRaises(m365.M365ResearchError),
            ):
                self.prepare(**changes)
        first = self.prepare()
        self.deliver(first)
        m365.assess(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            assessment_file=self.assessment(first),
        )
        audit = self.prepare(
            role="audit",
            candidate_file=self.source,
            scopes=["SCOPE-1"],
            context_mode="independent",
            context_note="Fresh unprimed audit.",
        )
        self.assertNotIn(
            "A candidate, not an accepted theorem",
            Path(audit["packet"]).read_text("utf-8"),
        )

    def test_launch_authorization_and_fresh_selection_are_checked_before_dispatch(self):
        first = self.prepare()
        client = Client(first)
        with self.assertRaises(m365.M365ResearchError):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                client=client,
            )
        self.assertEqual(client.dispatches, [])
        client.catalog = catalog([{"id": "gpt-6.2-astra", "efforts": ["xhigh"]}])
        with self.assertRaises(m365.M365ResearchError):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        self.assertEqual(client.dispatches, [])
        self.assertFalse((Path(first["request_dir"]) / "intent.json").exists())

    def test_runtime_round_trip_binds_message_and_preserves_truthful_settings(self):
        first = self.prepare()
        result, client = self.deliver(first)
        args, payload = client.dispatches[0]
        self.assertIn("--strict-selection", args)
        self.assertIn("--verbatim-stdin", args)
        self.assertEqual(payload, Path(first["wire"]).read_bytes())
        status_call = next(
            args for args, _ in client.calls if args[:2] == ["agent", "status"]
        )
        self.assertEqual(
            status_call[status_call.index("--message-id") + 1], "message-1"
        )
        self.assertEqual(result["message_id"], "message-1")
        self.assertIsNone(result["observed_model"])
        self.assertIsNone(result["observed_effort"])
        self.assertEqual(result["usage"]["credits"], 2.5)
        self.assertEqual(result["mathematical_acceptance"], "not_assessed")
        self.assertEqual(
            m365.collect(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                client=client,
            ),
            result,
        )
        self.assertEqual(len(client.dispatches), 1)

    def test_chat_round_trip_has_no_fake_native_id_or_requested_effort(self):
        first = self.prepare(role="landscape")
        result, client = self.deliver(first)
        self.assertNotIn("--effort", client.dispatches[0][0])
        self.assertIn("--verbatim-stdin", client.dispatches[0][0])
        self.assertIsNone(result["agent_id"])
        self.assertIsNone(result["observed_effort"])
        self.assertIsNone(result["observed_model"])
        self.assertIsNone(result["usage"]["credits"])
        self.assertEqual(result["usage"]["input_tokens"], 200)
        self.assertEqual(len(client.dispatches), 1)

    def test_chat_astra_round_trip_requests_max_without_claiming_it_was_observed(self):
        astra_chat = catalog(chat=[FABLE_CHAT, ASTRA_63_CHAT])
        first = self.prepare(catalog=astra_chat, profile="max")
        client = Client(first)
        client.catalog = astra_chat
        result, client = self.deliver(first, client)
        args = client.dispatches[0][0]
        self.assertEqual(args[:3], ["generate", "--backend", "chat"])
        self.assertEqual(args[args.index("-m") + 1], "gpt-6.3-astra")
        self.assertEqual(args[args.index("--effort") + 1], "max")
        self.assertIn("--strict-selection", args)
        self.assertEqual(result["status"], "delivered")
        self.assertEqual(result["requested"]["reasoning_effort"], "max")
        self.assertIsNone(result["observed_effort"])

    def test_cli_refusing_chat_effort_is_recorded_as_not_started(self):
        astra_chat = catalog(chat=[FABLE_CHAT, ASTRA_63_CHAT])
        for code in ("strict_selection_failed", "effort_control_unavailable"):
            with self.subTest(code=code):
                project = "refused-" + code.split("_")[0]
                first = self.prepare(catalog=astra_chat, profile="max", project=project)
                refusal = {"code": code, "exit_code": 2}
                client = Client(first, launch_error=(2, refusal))
                client.catalog = astra_chat
                result = m365.launch(
                    root=self.root,
                    project=project,
                    request_id=first["request_id"],
                    authorized=True,
                    client=client,
                )
                self.assertEqual(result["status"], "not_started")
                self.assertIsNone(result["mathematical_verdict"])
                self.assertEqual(len(client.dispatches), 1)

    def test_a_server_error_with_a_refusal_code_stays_unknown(self):
        # The CLI exits 2 for an HTTP 400 too, after the packet went out; its error has a status.
        astra_chat = catalog(chat=[FABLE_CHAT, ASTRA_63_CHAT])
        first = self.prepare(catalog=astra_chat, profile="max")
        refusal = {"code": "strict_selection_failed", "exit_code": 2, "status": 400}
        client = Client(first, launch_error=(2, refusal))
        client.catalog = astra_chat
        with self.assertRaisesRegex(m365.M365ResearchError, "remains unknown"):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        self.assertTrue((Path(first["request_dir"]) / "intent.json").exists())
        self.assertFalse((Path(first["request_dir"]) / "failure.json").exists())

    def test_effort_control_unavailable_is_no_refusal_on_the_runtime(self):
        first = self.prepare()
        refusal = {"code": "effort_control_unavailable", "exit_code": 2}
        client = Client(first, launch_error=(2, refusal))
        with self.assertRaisesRegex(m365.M365ResearchError, "remains unknown"):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        self.assertFalse((Path(first["request_dir"]) / "failure.json").exists())

    def launch_chat(self, project):
        astra_chat = catalog(chat=[FABLE_CHAT, ASTRA_63_CHAT])
        first = self.prepare(catalog=astra_chat, profile="max", project=project)
        client = Client(first)
        client.catalog = astra_chat

        def launch(**options):
            return m365.launch(
                root=self.root,
                project=project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
                **options,
            )

        return first, client, launch

    def test_chat_launch_refuses_inherited_routing_until_each_is_accepted(self):
        first, client, launch = self.launch_chat("routed")
        os.environ["M365_SCENARIO"] = "OfficeWebIncludedCopilot"
        os.environ["M365_COPILOT_API_PROXY"] = "http://user:secret@127.0.0.1:4143/v1"
        with self.assertRaisesRegex(
            m365.M365ResearchError, "M365_COPILOT_API_PROXY, M365_SCENARIO"
        ):
            launch()
        with self.assertRaisesRegex(m365.M365ResearchError, "M365_SCENARIO"):
            launch(accept_chat_env=["M365_COPILOT_API_PROXY"])
        self.assertEqual(client.dispatches, [])
        self.assertFalse((Path(first["request_dir"]) / "intent.json").exists())
        self.assertEqual(
            launch(accept_chat_env=["M365_SCENARIO", "M365_COPILOT_API_PROXY"])[
                "status"
            ],
            "launched",
        )
        intent = json.loads(
            (Path(first["request_dir"]) / "intent.json").read_text("utf-8")
        )
        # Accepted values go on record, a proxy URL without its credentials.
        self.assertEqual(
            intent["chat_env"],
            {
                "M365_SCENARIO": "OfficeWebIncludedCopilot",
                "M365_COPILOT_API_PROXY": "http://127.0.0.1:4143/v1",
            },
        )

    def test_chat_routing_defaults_and_runtime_launches_need_no_acceptance(self):
        os.environ["M365_TRANSPORT"] = "ChatHub"
        os.environ["M365_WORK_IQ"] = "0"
        first, _, launch = self.launch_chat("defaults")
        self.assertEqual(launch()["status"], "launched")
        intent = json.loads(
            (Path(first["request_dir"]) / "intent.json").read_text("utf-8")
        )
        self.assertEqual(intent["chat_env"], {})
        os.environ["M365_SCENARIO"] = "OfficeWebIncludedCopilot"
        runtime = self.prepare(project="runtime-route")
        self.assertEqual(
            m365.launch(
                root=self.root,
                project="runtime-route",
                request_id=runtime["request_id"],
                authorized=True,
                client=Client(runtime),
            )["status"],
            "launched",
        )
        with self.assertRaisesRegex(
            m365.M365ResearchError, "Unknown --accept-chat-env name: PATH"
        ):
            m365._chat_env(["PATH"])
        args = m365._parser().parse_args(
            [
                "launch",
                "--root",
                "r",
                "--project",
                "p",
                "--request",
                "x",
                "--accept-chat-env",
                "M365_SCENARIO",
            ]
        )
        self.assertEqual(args.accept_chat_env, ["M365_SCENARIO"])

    def test_an_empty_routing_variable_counts_as_set_where_the_cli_reads_it_so(self):
        first, client, launch = self.launch_chat("empty")
        os.environ["M365_TURN_CHUNK_BYTES"] = ""
        with self.assertRaisesRegex(m365.M365ResearchError, "M365_TURN_CHUNK_BYTES"):
            launch()
        self.assertEqual(client.dispatches, [])
        self.assertFalse((Path(first["request_dir"]) / "intent.json").exists())
        del os.environ["M365_TURN_CHUNK_BYTES"]
        # An empty transport is Chathub, and the CLI trims an empty proxy URL away.
        os.environ["M365_TRANSPORT"] = ""
        os.environ["M365_COPILOT_API_PROXY"] = "  "
        os.environ["M365_WORK_IQ"] = ""
        self.assertEqual(m365._chat_env(["M365_WORK_IQ"]), {"M365_WORK_IQ": ""})

    def test_a_saved_history_needs_acceptance_only_for_the_value_the_cli_reads(self):
        for value in ("", "0", "true", " 1"):
            os.environ["M365_SAVE_HISTORY"] = value
            self.assertEqual(m365._chat_env([]), {})
        os.environ["M365_SAVE_HISTORY"] = "1"
        with self.assertRaisesRegex(m365.M365ResearchError, "M365_SAVE_HISTORY"):
            m365._chat_env([])
        self.assertEqual(
            m365._chat_env(["M365_SAVE_HISTORY"]), {"M365_SAVE_HISTORY": "1"}
        )

    def test_a_proxy_url_is_recorded_without_credentials_or_refused(self):
        os.environ["M365_COPILOT_API_PROXY"] = (
            "https://user:secret@proxy.example:4143/v1?key=abc#x"
        )
        self.assertEqual(
            m365._chat_env(["M365_COPILOT_API_PROXY"]),
            {"M365_COPILOT_API_PROXY": "https://proxy.example:4143/v1"},
        )
        for bad in ("user:secret@127.0.0.1:4143/v1", "http://[::1:4143/v1"):
            with self.subTest(bad=bad):
                os.environ["M365_COPILOT_API_PROXY"] = bad
                with self.assertRaisesRegex(
                    m365.M365ResearchError, "M365_COPILOT_API_PROXY"
                ):
                    m365._chat_env(["M365_COPILOT_API_PROXY"])

    def test_a_chat_packet_past_one_turn_is_refused_before_dispatch(self):
        short = {**ASTRA_63_CHAT, "one_turn_chars": 200}
        with self.assertRaisesRegex(
            m365.M365ResearchError, "reads 200 in one Chat turn"
        ):
            self.prepare(catalog=catalog(chat=[FABLE_CHAT, short]), profile="max")
        roomy = catalog(
            chat=[FABLE_CHAT, {**ASTRA_63_CHAT, "one_turn_chars": 2_600_000}]
        )
        first = self.prepare(catalog=roomy, profile="max")
        client = Client(first)
        client.catalog = catalog(chat=[FABLE_CHAT, short])
        with self.assertRaisesRegex(m365.M365ResearchError, "one Chat turn"):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        self.assertEqual(client.dispatches, [])
        self.assertFalse((Path(first["request_dir"]) / "intent.json").exists())

    def test_missing_verbatim_capability_blocks_dispatch_before_intent(self):
        first = self.prepare()
        client = Client(first)
        client.usage["commands"][0]["flags"].pop()
        with self.assertRaisesRegex(m365.M365ResearchError, "verbatim"):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        self.assertEqual(client.dispatches, [])
        self.assertFalse((Path(first["request_dir"]) / "intent.json").exists())

    def test_chat_without_terminal_finish_reason_keeps_duplicate_and_cleanup_guards(
        self,
    ):
        first = self.prepare(role="landscape")
        result, client = self.deliver(first, Client(first, finish_reason=None))
        self.assertEqual(result["status"], "unknown")
        self.assertFalse((Path(first["request_dir"]) / "failure.json").exists())
        with self.assertRaises(m365.M365ResearchError):
            self.prepare(role="landscape")
        with self.assertRaises(m365.M365ResearchError):
            m365.cleanup(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        self.assertEqual(len(client.dispatches), 1)

    def test_dispatch_uses_the_checked_buffer_if_disk_bytes_change_during_capability_query(
        self,
    ):
        first = self.prepare()
        original_wire = Path(first["wire"]).read_bytes()
        client = Client(
            first,
            on_models=lambda: Path(first["wire"]).write_bytes(
                b"Altered after admission."
            ),
        )
        m365.launch(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            authorized=True,
            client=client,
        )
        self.assertEqual(client.dispatches[0][1], original_wire)
        with self.assertRaisesRegex(m365.M365ResearchError, "checksum"):
            m365.status(root=self.root, project=self.project)

    def test_lost_launch_identity_preserves_guard_and_blocks_resubmission(self):
        first = self.prepare()
        client = Client(first, malformed=True)
        with self.assertRaises(m365.M365ResearchError):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        self.assertEqual(
            m365.status(root=self.root, project=self.project)["requests"][0]["status"],
            "launch_unknown",
        )
        with self.assertRaises(m365.M365ResearchError):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        self.assertEqual(len(client.dispatches), 1)
        self.assertTrue(
            (Path(first["request_dir"]) / "private" / "launch.stdout").exists()
        )

    def test_unknown_launch_output_is_sealed_against_silent_changes(self):
        first = self.prepare()
        client = Client(first, malformed=True)
        with self.assertRaises(m365.M365ResearchError):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        (Path(first["request_dir"]) / "private" / "launch.stdout").write_bytes(
            b"altered"
        )
        with self.assertRaisesRegex(m365.M365ResearchError, "checksum"):
            m365.status(root=self.root, project=self.project)

    def test_reconcile_recovers_a_lost_local_receipt_without_another_model_call(self):
        first = self.prepare()
        client = Client(first)
        m365.launch(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            authorized=True,
            client=client,
        )
        (Path(first["request_dir"]) / "launch.json").unlink()
        self.assertEqual(
            m365.status(root=self.root, project=self.project)["requests"][0]["status"],
            "launch_unknown",
        )
        self.assertTrue(
            callable(getattr(m365, "reconcile", None)),
            "Missing no-dispatch reconciliation.",
        )
        m365.reconcile(
            root=self.root, project=self.project, request_id=first["request_id"]
        )
        result = m365.collect(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            client=client,
        )
        self.assertEqual(result["status"], "delivered")
        self.assertEqual(len(client.dispatches), 1)

    def lose_chat_receipt(self, request, **evidence_fields):
        client = Client(request, launch_timeout=True)
        with self.assertRaisesRegex(m365.M365ResearchError, "timed out"):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=request["request_id"],
                authorized=True,
                client=client,
            )
        evidence = self.root / "evidence.json"
        evidence.write_text(
            json.dumps(
                {
                    "request_id": request["request_id"],
                    "packet_sha256": request["packet_sha256"],
                    **evidence_fields,
                }
            ),
            encoding="utf-8",
        )
        m365.reconcile(
            root=self.root,
            project=self.project,
            request_id=request["request_id"],
            evidence_file=evidence,
            reason="The reply in the saved Copilot thread names this request and packet.",
        )
        return client

    def test_a_lost_chat_receipt_is_collected_from_evidence_carrying_the_reply(self):
        first = self.prepare(role="landscape")
        reply = Client(first).delivery()
        client = self.lose_chat_receipt(
            first,
            text=reply,
            finish_reason="stop",
            usage={"prompt_tokens": 200, "completion_tokens": 50},
        )
        result = m365.collect(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            client=client,
        )
        self.assertEqual(result["status"], "delivered")
        self.assertEqual(result["evidence"], "private/reconciliation.json")
        self.assertIn("not a CLI capture", result["reply_provenance"])
        self.assertIsNone(result["usage"]["input_tokens"])
        self.assertEqual(
            (Path(first["request_dir"]) / "answer.md").read_bytes(),
            reply.encode("utf-8"),
        )
        self.assertEqual(
            m365.status(root=self.root, project=self.project)["requests"][0]["status"],
            "delivered",
        )
        self.assertEqual(len(client.dispatches), 1)

    def test_a_recovered_chat_reply_must_name_this_packet(self):
        first = self.prepare(role="landscape")
        reply = Client({**first, "packet_sha256": "0" * 64}).delivery()
        client = self.lose_chat_receipt(first, text=reply, finish_reason="stop")
        result = m365.collect(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            client=client,
        )
        self.assertEqual(result["status"], "incomplete_delivery")
        self.assertEqual(result["evidence"], "private/reconciliation.json")
        self.assertFalse((Path(first["request_dir"]) / "answer.md").exists())
        self.assertEqual(
            m365.status(root=self.root, project=self.project)["requests"][0]["status"],
            "incomplete_delivery",
        )

    def test_a_chat_reconciled_without_its_reply_says_how_to_close_it(self):
        first = self.prepare(role="landscape")
        client = self.lose_chat_receipt(first)
        with self.assertRaisesRegex(m365.M365ResearchError, "record-failure"):
            m365.collect(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                client=client,
            )
        self.assertEqual(
            m365.status(root=self.root, project=self.project)["requests"][0]["status"],
            "launched",
        )
        self.assertEqual(len(client.dispatches), 1)

    def test_context_loss_is_preserved_as_operational_failure_not_a_math_verdict(self):
        first = self.prepare()
        result, _ = self.deliver(first, Client(first, lost=True))
        self.assertEqual(result["status"], "context_lost")
        self.assertIsNone(result["mathematical_verdict"])
        self.assertFalse((Path(first["request_dir"]) / "completion.json").exists())

    def test_packet_tampering_blocks_dispatch_and_status(self):
        first = self.prepare()
        Path(first["wire"]).write_bytes(b"clipped")
        client = Client(first)
        with self.assertRaises(m365.M365ResearchError):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        with self.assertRaises(m365.M365ResearchError):
            m365.status(root=self.root, project=self.project)
        self.assertEqual(client.dispatches, [])

    def test_scope_gaps_override_clean_grades_and_changed_candidates_cannot_inherit_review(
        self,
    ):
        first = self.prepare(
            role="audit",
            candidate_file=self.source,
            scopes=["SCOPE-1"],
            context_mode="independent",
            context_note="Fresh scoped audit.",
        )
        report = self.review(
            first,
            gaps=[
                {
                    "scope_id": "SCOPE-1",
                    "location": "paragraph 2",
                    "issue": "An existence step is unproved.",
                }
            ],
        )
        result, _ = self.deliver(first, Client(first, review=report))
        self.assertEqual(result["model_review"]["verdict"], "defects")
        with self.assertRaises(m365.M365ResearchError):
            m365.assess(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                assessment_file=self.assessment(first, disposition="continue"),
            )
        self.source.write_bytes(b"Revised candidate.")
        with self.assertRaises(m365.M365ResearchError):
            m365.assess(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                assessment_file=self.assessment(first, disposition="repair"),
            )

    def test_missing_review_coverage_is_incomplete_not_a_clean_audit(self):
        first = self.prepare(
            role="audit",
            candidate_file=self.source,
            scopes=["SCOPE-1"],
            context_mode="independent",
            context_note="Fresh scoped audit.",
        )
        report = self.review(first)
        report["scopes"] = []
        result, _ = self.deliver(first, Client(first, review=report))
        self.assertEqual(result["status"], "incomplete_delivery")
        self.assertIsNone(result["mathematical_verdict"])

    def test_stale_frozen_version_can_be_replanned_but_cannot_promote_changed_bytes(
        self,
    ):
        options = {
            "role": "audit",
            "candidate_file": self.source,
            "scopes": ["SCOPE-1"],
            "context_mode": "independent",
            "context_note": "Fresh candidate/source-bound audit.",
        }
        first = self.prepare(**options)
        self.deliver(first, Client(first, review=self.review(first)))
        self.source.write_bytes(b"Revised candidate V2.")
        with self.assertRaises(m365.M365ResearchError):
            m365.assess(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                assessment_file=self.assessment(first),
            )
        with self.assertRaises(m365.M365ResearchError):
            self.prepare(**options)
        receipt = m365.assess(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            assessment_file=self.assessment(first, disposition="replan"),
        )
        self.assertTrue(receipt["stale_sources_at_assessment"])
        self.assertEqual(receipt["candidate_sha256"], first["candidate_sha256"])
        revised = self.prepare(**options)
        self.assertNotEqual(revised["candidate_sha256"], first["candidate_sha256"])
        self.assertFalse((Path(revised["request_dir"]) / "completion.json").exists())

    def test_malformed_scope_ids_are_preserved_as_incomplete_delivery_not_a_crash(self):
        first = self.prepare(
            role="audit",
            candidate_file=self.source,
            scopes=["SCOPE-1"],
            context_mode="independent",
            context_note="Fresh scoped audit.",
        )
        report = self.review(first)
        report["scopes"][0]["id"] = ["SCOPE-1"]
        result, _ = self.deliver(first, Client(first, review=report))
        self.assertEqual(result["status"], "incomplete_delivery")

    def test_repairs_name_an_obligation_and_only_repeated_obligations_trigger_replanning(
        self,
    ):
        for obligation, expected in (
            ("existence-step", ["repair"]),
            ("limit-step", ["repair"]),
            ("existence-step", ["landscape"]),
        ):
            first = self.prepare(
                role="audit",
                candidate_file=self.source,
                scopes=["SCOPE-1"],
                context_mode="independent",
                context_note="A fresh source-bound check.",
            )
            report = self.review(
                first,
                gaps=[
                    {
                        "scope_id": "SCOPE-1",
                        "location": obligation,
                        "issue": "An argument is missing.",
                    }
                ],
            )
            self.deliver(first, Client(first, review=report))
            path = self.assessment(first, disposition="repair")
            with self.assertRaises(m365.M365ResearchError):
                m365.assess(
                    root=self.root,
                    project=self.project,
                    request_id=first["request_id"],
                    assessment_file=path,
                )
            assessment = json.loads(path.read_text("utf-8"))
            assessment["repair_obligation"] = obligation
            path.write_text(json.dumps(assessment), encoding="utf-8")
            m365.assess(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                assessment_file=path,
            )
            self.assertEqual(
                m365.status(root=self.root, project=self.project)["next_roles"],
                expected,
            )

    def test_clean_audit_recommends_synthesis_but_never_accepts_theorem(self):
        first = self.prepare(
            role="audit",
            candidate_file=self.source,
            scopes=["SCOPE-1"],
            context_mode="independent",
            context_note="Fresh scoped audit.",
        )
        self.deliver(first, Client(first, review=self.review(first)))
        assessment = m365.assess(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            assessment_file=self.assessment(first),
        )
        self.assertEqual(assessment["mathematical_acceptance"], "not_assessed")
        state = m365.status(root=self.root, project=self.project)
        self.assertEqual(state["next_roles"], ["synthesis"])

    def test_cleanup_cannot_destroy_unknown_or_unarchived_work(self):
        first = self.prepare()
        client = Client(first)
        with self.assertRaises(m365.M365ResearchError):
            m365.cleanup(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        self.assertFalse(
            any(args[:2] == ["agent", "delete"] for args, _ in client.calls)
        )
        self.deliver(first, client)
        m365.cleanup(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            authorized=True,
            client=client,
        )
        self.assertEqual(
            sum(args[:2] == ["agent", "delete"] for args, _ in client.calls), 1
        )
        self.assertTrue((Path(first["request_dir"]) / "answer.md").exists())

    def test_cleanup_archives_already_missing_owned_task_and_does_not_retry(self):
        first = self.prepare()
        client = Client(
            first,
            cleanup_response=(
                1,
                {
                    "deleted": [],
                    "missing": ["11111111-2222-4333-8444-555555555555"],
                    "files_deleted": [],
                },
            ),
        )
        self.deliver(first, client)
        receipt = m365.cleanup(
            root=self.root,
            project=self.project,
            request_id=first["request_id"],
            authorized=True,
            client=client,
        )
        self.assertTrue(receipt["already_missing"])
        self.assertTrue(
            (Path(first["request_dir"]) / "private" / "cleanup-0001.stdout").exists()
        )
        self.assertTrue((Path(first["request_dir"]) / "answer.md").exists())
        self.assertEqual(
            m365.cleanup(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            ),
            receipt,
        )
        self.assertEqual(
            sum(args[:2] == ["agent", "delete"] for args, _ in client.calls), 1
        )

    def test_cleanup_does_not_accept_another_tasks_missing_response(self):
        first = self.prepare()
        client = Client(
            first, cleanup_response=(1, {"deleted": [], "missing": ["another-task"]})
        )
        self.deliver(first, client)
        with self.assertRaises(m365.M365ResearchError):
            m365.cleanup(
                root=self.root,
                project=self.project,
                request_id=first["request_id"],
                authorized=True,
                client=client,
            )
        self.assertFalse((Path(first["request_dir"]) / "cleanup.json").exists())

    def evidence(self, text="M365 refused before sending: sign-in required."):
        path = self.root / "m365-error.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def test_a_signed_out_m365_sends_nothing_and_hands_the_request_to_native(self):
        request = self.prepare()

        class SignedOut(Client):
            def call(self, args, *, input_data=None):
                if args[0] == "models":
                    self.calls.append((list(args), input_data))
                    error = {
                        "error": "Sign in to M365 Copilot again.",
                        "kind": "auth",
                        "exit_code": 3,
                    }
                    return subprocess.CompletedProcess(
                        args, 3, b"", json.dumps(error).encode("utf-8")
                    )
                return super().call(args, input_data=input_data)

        client = SignedOut(request)
        with self.assertRaisesRegex(
            m365.M365ResearchError, r"unavailable \(auth, exit 3\).*Nothing was sent"
        ):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=request["request_id"],
                authorized=True,
                client=client,
            )
        self.assertEqual(client.dispatches, [])
        output = io.StringIO()
        code = m365.main(
            [
                "fallback",
                "--root",
                str(self.root),
                "--project",
                self.project,
                "--request",
                request["request_id"],
                "--reason",
                "M365 sign-in expired.",
                "--evidence-file",
                str(self.evidence()),
            ],
            stdout=output,
        )
        handed = json.loads(output.getvalue())
        self.assertEqual(
            (
                code,
                handed["profile"],
                handed["closed_not_started"],
                [lane["role"] for lane in handed["run_natively"]],
            ),
            (0, "ultra", [request["request_id"]], ["construction"]),
        )
        self.assertEqual(
            m365.status(root=self.root, project=self.project)["requests"][0]["status"],
            "not_started",
        )
        # The M365 records don't block the action from using M365 again later.
        self.prepare(prompt="The same step, once M365 is signed in again.")

    def test_fallback_never_reruns_delivered_or_possibly_running_work(self):
        delivered = self.prepare()
        self.deliver(delivered)
        unknown = self.prepare(action_id="other-step")
        with self.assertRaises(m365.M365ResearchError):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=unknown["request_id"],
                authorized=True,
                client=Client(unknown, malformed=True),
            )
        for request, message in ((delivered, "assess"), (unknown, "launch_unknown")):
            with (
                self.subTest(message=message),
                self.assertRaisesRegex(m365.M365ResearchError, message),
            ):
                m365.fallback(
                    root=self.root,
                    project=self.project,
                    request_id=request["request_id"],
                    reason="M365 failed.",
                    evidence_file=self.evidence(),
                )
        self.assertEqual(
            [
                row["status"]
                for row in m365.status(root=self.root, project=self.project)["requests"]
            ],
            ["delivered", "launch_unknown"],
        )


class M365WaveTests(unittest.TestCase):
    def setUp(self):
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        for name in m365.CHAT_ROUTING_ENV:
            os.environ.pop(name, None)
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.project = "m365-test"
        self.source = self.root / "proof.txt"
        self.source.write_bytes(b"Complete source.\n")

    def open_wave(self, phase):
        return m365.wave_open(
            root=self.root, project=self.project, action_id="root-bridge", phase=phase
        )

    def lane(self, wave, **changes):
        values = {
            "root": self.root,
            "project": self.project,
            "catalog": WAVE_CATALOG,
            "prompt": "Execute one bounded lane.",
            "action_id": "root-bridge",
            "role": "construction",
            "profile": "ultra",
            "sources": [self.source],
            "wave_id": wave["wave_id"],
        }
        values.update(changes)
        return m365.prepare(**values)

    def launch(self, wave, client, **changes):
        values = {
            "root": self.root,
            "project": self.project,
            "wave_id": wave["wave_id"],
            "authorized": True,
            "max_calls": 3,
            "max_concurrent": 3,
            "stagger_seconds": 0,
            "client": client,
        }
        values.update(changes)
        return m365.launch_wave(**values)

    def test_lanes_run_concurrently_and_each_answer_binds_its_own_request(self):
        wave = self.open_wave("draft")
        lanes = [
            self.lane(wave, prompt=f"Strategy {name}.", model_id=model)
            for name, model in (("A", None), ("B", None), ("C", "claude-fable"))
        ]
        client = LaneClient(lanes)
        result = self.launch(wave, client)
        self.assertEqual([lane["status"] for lane in result["lanes"]], ["launched"] * 3)
        self.assertGreaterEqual(client.peak, 2)
        self.assertEqual(len(client.dispatches), 3)
        self.assertEqual(
            sorted(lane["model"] for lane in result["lanes"]),
            ["claude-fable", "gpt-6.3-astra", "gpt-6.3-astra"],
        )
        for lane in lanes:
            intent = m365.records._read_record(
                Path(lane["request_dir"]) / "intent.json"
            )
            self.assertEqual(
                (intent["wave_id"], intent["authorized_calls"]), (wave["wave_id"], 1)
            )
        collected = m365.collect_wave(
            root=self.root, project=self.project, wave_id=wave["wave_id"], client=client
        )
        self.assertEqual(
            [lane["status"] for lane in collected["lanes"]], ["delivered"] * 3
        )
        self.assertEqual(
            m365.status(root=self.root, project=self.project)["waves"][0]["next"],
            "assess",
        )
        with self.assertRaisesRegex(m365.M365ResearchError, "assessment"):
            self.open_wave("screen")
        assessment = self.root / "assessment.json"
        assessment.write_text(
            json.dumps(
                {
                    "request_id": lanes[0]["request_id"],
                    "disposition": "continue",
                    "rationale": "Strategy A survives the coordinator's check.",
                }
            ),
            encoding="utf-8",
        )
        m365.assess(
            root=self.root,
            project=self.project,
            request_id=lanes[0]["request_id"],
            assessment_file=assessment,
        )
        collected = m365.collect_wave(
            root=self.root, project=self.project, wave_id=wave["wave_id"], client=client
        )
        self.assertEqual(
            [lane["status"] for lane in collected["lanes"]],
            ["assessed", "delivered", "delivered"],
        )

    def test_a_wave_needs_authority_and_ceilings_and_keeps_its_lanes_fixed(self):
        wave = self.open_wave("draft")
        lanes = [self.lane(wave, prompt=f"Strategy {name}.") for name in "AB"]
        client = LaneClient(lanes)
        for changes, message in (
            ({"authorized": False}, "authorize"),
            ({"max_calls": 1}, "max-calls"),
            ({"daily_limit": 1}, "daily-limit"),
        ):
            with (
                self.subTest(changes=changes),
                self.assertRaisesRegex(m365.M365ResearchError, message),
            ):
                self.launch(wave, client, **changes)
        self.assertEqual(client.calls, [])
        with self.assertRaisesRegex(m365.M365ResearchError, "pending"):
            m365.prepare(
                root=self.root,
                project=self.project,
                catalog=WAVE_CATALOG,
                prompt="Outside the wave.",
                action_id="root-bridge",
                sources=[self.source],
            )
        with self.assertRaisesRegex(m365.M365ResearchError, "launch-wave"):
            m365.launch(
                root=self.root,
                project=self.project,
                request_id=lanes[0]["request_id"],
                authorized=True,
                client=client,
            )
        self.launch(wave, client)
        with self.assertRaisesRegex(m365.M365ResearchError, "fixed"):
            self.lane(wave, prompt="A late lane.")

    def test_a_throttled_lane_stops_the_wave_and_unsent_lanes_wait(self):
        wave = self.open_wave("draft")
        lanes = [self.lane(wave, prompt=f"Strategy {name}.") for name in "ABC"]
        client = LaneClient(lanes, throttle_first=1)
        result = self.launch(wave, client, max_concurrent=1)
        self.assertTrue(result["throttled"])
        self.assertEqual(
            [lane["status"] for lane in result["lanes"]],
            ["not_started", "held", "held"],
        )
        self.assertFalse((Path(lanes[1]["request_dir"]) / "intent.json").exists())
        again = self.launch(wave, client)
        self.assertEqual(
            [lane["status"] for lane in again["lanes"]], ["launched", "launched"]
        )
        # The throttled lane is terminal; only the two held lanes went out.
        self.assertEqual(len(client.dispatches), 3)

    def test_a_turn_the_budget_holds_back_unsent_also_stops_the_wave(self):
        wave = self.open_wave("draft")
        lanes = [self.lane(wave, prompt=f"Strategy {name}.") for name in "AB"]
        client = LaneClient(lanes, throttle_first=1, throttle_code="m365_throttle_hold")
        result = self.launch(wave, client, max_concurrent=1)
        self.assertEqual(
            [lane["status"] for lane in result["lanes"]], ["not_started", "held"]
        )
        self.assertTrue(result["throttled"])
        self.assertIn("Not sent", result["lanes"][0]["reason"])

    def test_a_wave_that_delivered_nothing_runs_its_phase_again(self):
        wave = self.open_wave("draft")
        self.launch(wave, LaneClient([self.lane(wave)], throttle_first=1))
        status = m365.status(root=self.root, project=self.project)["waves"][0]
        self.assertEqual(
            ([lane["status"] for lane in status["lanes"]], status["next"]),
            (["not_started"], "draft"),
        )

    def test_a_lane_that_fails_locally_does_not_hide_what_the_others_sent(self):
        wave = self.open_wave("draft")
        lanes = [self.lane(wave, prompt=f"Strategy {name}.") for name in "ABC"]
        ids = [lane["request_id"] for lane in lanes]
        client, write = LaneClient(lanes), m365.records._write_record

        def disk_full(path, value):
            # B fails after its call went out; C, before its intent.
            if (path.parent.name, path.name) in {
                (ids[1], "attempt.json"),
                (ids[2], "intent.json"),
            }:
                raise OSError("No space left on device")
            return write(path, value)

        with mock.patch.object(m365.records, "_write_record", disk_full):
            result = self.launch(wave, client)
        self.assertEqual(
            [lane["status"] for lane in result["lanes"]],
            ["launched", "launch_unknown", "held"],
        )
        self.assertEqual(
            (result["unknown"], result["held"], result["errors"]),
            ([ids[1]], [ids[2]], ids[1:]),
        )
        self.assertEqual(len(client.dispatches), 2)

    def test_calls_already_started_from_this_root_count_toward_the_daily_limit(self):
        first = self.open_wave("draft")
        lanes = [self.lane(first)]
        client = LaneClient(lanes)
        self.launch(first, client)
        m365.collect_wave(
            root=self.root,
            project=self.project,
            wave_id=first["wave_id"],
            client=client,
        )
        second = m365.wave_open(
            root=self.root, project=self.project, action_id="next-step", phase="draft"
        )
        more = [
            self.lane(second, action_id="next-step", prompt=f"Strategy {name}.")
            for name in "BC"
        ]
        client.prepared.update({lane["request_id"]: lane for lane in more})
        with self.assertRaisesRegex(m365.M365ResearchError, "1 M365 calls started"):
            self.launch(second, client, daily_limit=2)
        self.assertEqual(len(client.dispatches), 1)
        self.launch(second, client, daily_limit=3)
        self.assertEqual(len(client.dispatches), 3)

    def test_ultra_reviews_of_one_candidate_span_two_model_families(self):
        candidate = self.root / "candidate.md"
        candidate.write_text("Candidate proof.\n", encoding="utf-8")
        wave = self.open_wave("screen")
        review = {
            "role": "audit",
            "candidate_file": candidate,
            "scopes": ["SCOPE-1"],
            "context_mode": "independent",
            "context_note": "Fresh review of the frozen candidate.",
        }
        astra = [self.lane(wave, prompt=f"Audit {n}.", **review) for n in "AB"]
        client = LaneClient(astra)
        with self.assertRaisesRegex(m365.M365ResearchError, "two model families"):
            self.launch(wave, client)
        self.assertEqual(client.calls, [])
        fable = self.lane(wave, prompt="Audit C.", model_id="claude-fable", **review)
        client.prepared[fable["request_id"]] = fable
        result = self.launch(wave, client)
        self.assertEqual(
            sorted(lane["model"] for lane in result["lanes"]),
            ["claude-fable", "gpt-6.3-astra", "gpt-6.3-astra"],
        )

    def test_a_throttled_review_leaves_no_second_family_for_the_held_ones(self):
        candidate = self.root / "candidate.md"
        candidate.write_text("Candidate proof.\n", encoding="utf-8")
        wave = self.open_wave("screen")
        review = {
            "role": "audit",
            "candidate_file": candidate,
            "scopes": ["SCOPE-1"],
            "context_mode": "independent",
            "context_note": "Fresh review of the frozen candidate.",
        }
        lanes = [
            self.lane(wave, prompt="Audit F.", model_id="claude-fable", **review),
            *(self.lane(wave, prompt=f"Audit {n}.", **review) for n in "AB"),
        ]
        client = LaneClient(lanes, throttle_first=1)
        self.launch(wave, client, max_concurrent=1)
        with self.assertRaisesRegex(m365.M365ResearchError, "two model families"):
            self.launch(wave, client)
        self.assertEqual(len(client.dispatches), 1)
        evidence = self.root / "evidence.txt"
        evidence.write_text("Closed unsent: no second family remains.\n", "utf-8")
        for lane in lanes[1:]:
            m365.record_failure(
                root=self.root,
                project=self.project,
                request_id=lane["request_id"],
                outcome="not_started",
                reason="Held after the Fable review was throttled.",
                evidence_file=evidence,
            )
        self.assertEqual(
            m365.status(root=self.root, project=self.project)["waves"][0]["next"],
            "screen",
        )
        self.open_wave("screen")

    def test_opus_on_the_runtime_is_a_second_family_when_fable_is_not_offered(self):
        no_fable = catalog(
            runtime=[
                {"id": "gpt-6.2-astra", "efforts": ["xhigh", "max"]},
                {"id": "opus-5.5", "efforts": ["xhigh", "max"]},
                {"id": "opus-5.6", "efforts": ["xhigh", "max"]},
            ],
            chat=[
                {**FABLE_MAX_CHAT, "offered": False, "efforts": []},
                ASTRA_63_CHAT,
            ],
        )
        for name in ("opus-5.5", "opus-5.6"):
            opus = m365.select_model(no_fable, role="audit", model_id=name)
            self.assertEqual(
                (opus["model"], opus["backend"], opus["reasoning_effort"]),
                (name, "cowork", "max"),
            )
        for profile, model in (("max", "opus-5.5"), ("ultra", "claude-opus-5.5")):
            with (
                self.subTest(profile=profile, model=model),
                self.assertRaises(m365.M365ResearchError),
            ):
                m365.select_model(
                    no_fable, profile=profile, role="audit", model_id=model
                )
        candidate = self.root / "candidate.md"
        candidate.write_text("Candidate proof.\n", encoding="utf-8")
        wave = self.open_wave("screen")
        review = {
            "catalog": no_fable,
            "role": "audit",
            "candidate_file": candidate,
            "scopes": ["SCOPE-1"],
            "context_mode": "independent",
            "context_note": "Fresh review of the frozen candidate.",
        }
        lanes = [
            self.lane(wave, prompt="Audit A.", **review),
            self.lane(wave, prompt="Audit B.", model_id="opus-5.5", **review),
        ]
        client = LaneClient(lanes)
        client.catalog = no_fable
        result = self.launch(wave, client)
        self.assertEqual(
            [(lane["model"], lane["backend"]) for lane in result["lanes"]],
            [("gpt-6.3-astra", "chat"), ("opus-5.5", "cowork")],
        )

    def test_records_and_commands_using_the_old_profile_names_still_work(self):
        self.assertEqual(
            m365.select_model(WAVE_CATALOG, profile="max-strict", role="audit"),
            m365.select_model(WAVE_CATALOG, profile="max", role="audit"),
        )
        old = m365.prepare(
            root=self.root,
            project=self.project,
            catalog=catalog(),
            prompt="Map the landscape.",
            action_id="root-bridge",
            profile="ensemble-ultra",
            role="landscape",
            sources=[self.source],
        )
        path = Path(old["request_dir"]) / "request.json"
        record = m365.records._read_record(path)
        self.assertEqual(record["profile"], "ultra")
        # A request written before the rename keeps its name and still launches.
        record["profile"] = "ensemble-ultra"
        path.unlink()
        m365.records._write_record(path, record)
        client = Client(old)
        m365.launch(
            root=self.root,
            project=self.project,
            request_id=old["request_id"],
            authorized=True,
            client=client,
        )
        collected = m365.collect(
            root=self.root,
            project=self.project,
            request_id=old["request_id"],
            client=client,
        )
        self.assertEqual(collected["status"], "delivered")

    def fallback(self, wave):
        evidence = self.root / "m365-error.txt"
        evidence.write_text("M365 throttled this account.", encoding="utf-8")
        return m365.fallback(
            root=self.root,
            project=self.project,
            wave_id=wave["wave_id"],
            reason="M365 is throttled; continue natively.",
            evidence_file=evidence,
        )

    def test_a_throttled_wave_hands_its_unsent_lanes_to_native(self):
        wave = self.open_wave("draft")
        lanes = [self.lane(wave, prompt=f"Strategy {name}.") for name in "ABC"]
        self.launch(wave, LaneClient(lanes, throttle_first=1), max_concurrent=1)
        handed = self.fallback(wave)
        ids = [lane["request_id"] for lane in lanes]
        self.assertEqual(
            (
                handed["closed_not_started"],
                [lane["request_id"] for lane in handed["run_natively"]],
                handed["calls_made"],
            ),
            (ids[1:], ids, 1),
        )
        self.open_wave("draft")

    def test_a_lane_that_may_be_running_keeps_its_wave_on_m365(self):
        wave = self.open_wave("draft")
        lanes = [self.lane(wave, prompt=f"Strategy {name}.") for name in "AB"]
        self.launch(wave, LaneClient(lanes))
        with self.assertRaisesRegex(m365.M365ResearchError, "launched"):
            self.fallback(wave)
        statuses = m365.status(root=self.root, project=self.project)["waves"][0]
        self.assertEqual(
            [lane["status"] for lane in statuses["lanes"]], ["launched", "launched"]
        )

    def test_native_workers_of_the_action_count_toward_the_wave_ceiling(self):
        wave = self.open_wave("draft")
        lanes = [self.lane(wave, prompt=f"Strategy {name}.") for name in "AB"]
        earlier = m365.records.prepare(
            root=self.root,
            project=self.project,
            catalog={
                "host": "test-host",
                "source": "Test host catalog",
                "observed_at": "2026-12-18T00:00:00Z",
                "models": [
                    {
                        "id": "gpt-6.3-astra",
                        "reasoning_efforts": ["max"],
                        "context_tiers": ["default"],
                    }
                ],
            },
            prompt="An earlier native attempt at the same action.",
            action_id="root-bridge",
            sources=[self.source],
        )
        m365.records.attach(
            root=self.root,
            project=self.project,
            request_id=earlier["request_id"],
            agent_id="native-agent-1",
        )
        client = LaneClient(lanes)
        with self.assertRaisesRegex(m365.M365ResearchError, "call 3"):
            self.launch(wave, client, max_calls=2)
        self.assertEqual(client.calls, [])
        self.launch(wave, client, max_calls=3)


class M365CliTests(unittest.TestCase):
    def test_entrypoint_exposes_opt_in_m365_without_changing_native_default(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "deep_think.py"), "m365", "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("prepare", result.stdout)
        self.assertIn("launch", result.stdout)


if __name__ == "__main__":
    unittest.main()
