#!/usr/bin/env python3
"""Opt-in M365 research dispatch, immutable packets, and scoped review receipts."""

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import native_research as records

M365ResearchError = records.NativeResearchError
FORMAT = "deep-think-m365-v1"
WAVE_FORMAT = "deep-think-m365-wave-v1"
PROFILES = ("max", "ultra")
# Earlier names, still accepted and read from existing records.
PROFILE_ALIASES = {"max-strict": "max", "ensemble-ultra": "ultra"}
WAVE_PHASES = ("frame", "draft", "screen", "repair", "audit", "synthesis")
PENDING = {"prepared", "launch_unknown", "launched"}
# Every lane process reads one shared turn budget, so concurrent lanes wait for
# the account's throttle instead of tripping it (m365-copilot-proxy turn-budget).
THROTTLE_ENV = {"M365_AVOID_THROTTLING": "1", "M365_DEBUG": "1"}
# The recorded reasons that mark a throttled lane and stop its wave.
THROTTLED = "M365 throttled this account before the model answered; wait for the throttle to lift."
BUDGET_HELD = "Not sent: the account's turn budget (M365_AVOID_THROTTLING) held this turn back to avoid or wait out a throttle."
# Chat refusals that leave the model's work undone: M365's own throttle, and the
# CLI proxy's turn budget refusing a turn it would wait too long for, unsent
# (m365-copilot-proxy turnBudgetHoldResponse).
THROTTLE_CODES = {
    "m365_throttled": THROTTLED,
    "m365_throttle_hold": BUDGET_HELD,
    "m365_turn_budget": BUDGET_HELD,
}
ROLES = ("landscape", "construction", "counterexample", "audit", "repair", "synthesis")
REVIEW_ROLES = {"counterexample", "audit"}
FABLE = re.compile(r"^(?:claude-)?fable(?:-[0-9][0-9.-]*)?$")
# Opus joins `ultra` only by name, and only where the agent runtime offers max:
# Chat sends it no effort. Newest first, for whoever picks one to name.
OPUS_IDS = ("opus-5.6", "opus-5.5")
OPUS = re.compile(r"^opus-5\.[56](?:-fast)?$")
# What m365-copilot-api and its in-process proxy read that changes how a Chat turn
# is served: the scenario and licence, and so the model that answers (GPT-6.3 Astra
# doesn't reason on the included scenario); the transport, and StreamHub's Work IQ
# search of the user's own files; whether a long packet goes whole or in parts the
# model works from a summary of; the proxy that serves it at all; and whether the
# thread stays in the user's history. Each lists the values that change nothing
# (trimmed, lower case); any other value, an empty one included, does, as the CLI
# reads it. The runtime route reads none of them.
CHAT_ROUTING_ENV = {
    "M365_SCENARIO": (),
    "M365_LICENSE_TYPE": (),
    "M365_TRANSPORT": ("", "chathub"),
    "M365_WORK_IQ": ("0",),
    "M365_TURN_CHUNK_BYTES": (),
    "M365_MAX_TURN_PARTS": (),
    "M365_COPILOT_API_PROXY": ("",),
    # Only the exact value 1 keeps the thread in the user's Copilot history, where
    # its reply can be found after a lost receipt; untested, it may also let
    # Copilot's memory personalize the turn. Every other value changes nothing.
    "M365_SAVE_HISTORY": (),
}
NEXT_ROLE = {
    "landscape": "construction",
    "construction": "counterexample",
    "counterexample": "audit",
    "audit": "synthesis",
    "repair": "counterexample",
}


class M365Client:
    def __init__(self, command=None, timeout=1800, env=None):
        if command is None:
            launcher = (
                Path.home() / ".local" / "share" / "m365-copilot-api" / "launch.mjs"
            )
            if os.name == "nt" and launcher.is_file():
                command = ["node", str(launcher)]
            else:
                executable = shutil.which("m365-copilot-api")
                if not executable or (
                    os.name == "nt" and executable.endswith((".ps1", ".cmd", ".bat"))
                ):
                    raise M365ResearchError(
                        "No stdin-safe M365 CLI found. Supply --launcher with the installed launch.mjs, or run this action natively: nothing was sent."
                    )
                command = [executable]
        self.command = list(command)
        self.timeout = timeout
        self.env = dict(env or {})

    def call(self, args, *, input_data=None):
        env = {**os.environ, **self.env}
        env["PYTHONUTF8"] = "1"
        return subprocess.run(
            self.command + list(args),
            input=input_data,
            capture_output=True,
            timeout=self.timeout,
            env=env,
            shell=False,
            check=False,
        )


def _decode(data, label):
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise M365ResearchError(
            f"Invalid complete UTF-8 JSON in {label}: {error}"
        ) from error
    if not isinstance(value, dict):
        raise M365ResearchError(f"{label} must be a JSON object.")
    return value


def _result(result, label):
    if result.returncode:
        raise M365ResearchError(
            f"{label} failed (exit {result.returncode}); reconcile preserved evidence before retrying."
        )
    return _decode(result.stdout, label)


def _base(root, project):
    return records._project_dir(root, project) / "m365"


def _folder(root, project, request_id):
    try:
        if str(uuid.UUID(request_id)) != request_id:
            raise ValueError("Noncanonical UUID")
    except (ValueError, AttributeError) as error:
        raise M365ResearchError("Use the exact lowercase request UUID.") from error
    return _base(root, project) / "requests" / request_id


def _catalog(catalog):
    for field in ("source", "observed_at"):
        records._text(catalog.get(field), f"Catalog {field}")
    try:
        observed = datetime.fromisoformat(catalog["observed_at"].replace("Z", "+00:00"))
    except ValueError as error:
        raise M365ResearchError("Catalog timestamp must be ISO-8601.") from error
    if observed.tzinfo is None:
        raise M365ResearchError("Catalog timestamp must include a timezone.")
    runtime = catalog.get("runtime")
    chat = catalog.get("chat")
    if not isinstance(runtime, dict) or runtime.get("live") is not True:
        raise M365ResearchError(
            "A live M365 runtime catalog is required; do not infer support from aliases."
        )
    if not isinstance(chat, dict) or not isinstance(chat.get("models"), list):
        raise M365ResearchError("Missing installed Chat transport catalog.")
    for section in (runtime, chat):
        models = section.get("models")
        if not isinstance(models, list):
            raise M365ResearchError("Catalog models must be an array.")
        ids = []
        for model in models:
            if not isinstance(model, dict):
                raise M365ResearchError("Catalog model entries must be objects.")
            ids.append(records._text(model.get("id"), "Model ID"))
            efforts = model.get("efforts", [])
            if not isinstance(efforts, list) or not all(
                isinstance(x, str) for x in efforts
            ):
                raise M365ResearchError("Advertised efforts must be a string array.")
        if len(set(ids)) != len(ids):
            raise M365ResearchError("Duplicate catalog model IDs.")
    return runtime["models"], chat["models"]


def _unavailable(result):
    """Why the CLI couldn't serve M365 at all; nothing was sent."""
    try:
        error = _decode(result.stderr, "CLI error")
    except M365ResearchError:
        error = {}
    kind = error.get("kind") or "error"
    detail = str(error.get("error") or "no details").rstrip(".")
    return (
        f"M365 is unavailable ({kind}, exit {result.returncode}): {detail}. "
        "Nothing was sent. Run this action natively instead (SKILL.md, "
        "'When M365 can't run'), or fix M365 and retry."
    )


def diagnose(*, client=None):
    client = client or M365Client()
    result = client.call(["models", "--live", "-o", "json", "--agent-mode"])
    if result.returncode:
        raise M365ResearchError(_unavailable(result))
    raw = _result(result, "Live M365 capability discovery")
    catalog = {
        "observed_at": records._now(),
        "source": "m365-copilot-api models --live -o json",
        "chat": raw.get("chat"),
        "runtime": raw.get("runtime"),
    }
    runtime, chat = _catalog(catalog)
    catalog["diagnosis"] = {
        "chat_selector_live": catalog["chat"].get("live") is True,
        "fable_chat": [
            {
                "id": m["id"],
                "offered": m.get("offered"),
                "efforts": m.get("efforts", []),
                "effort_control": m.get("effort_control"),
            }
            for m in chat
            if FABLE.fullmatch(m["id"])
        ],
        "fable_runtime": [
            {"id": m["id"], "efforts": m.get("efforts", [])}
            for m in runtime
            if FABLE.fullmatch(m["id"])
        ],
        "note": "Deep Think requests Chat max, with --strict-selection, only where the live model selector offers it, and records it as requested, not observed. Successful text and model labels do not establish internal effort or model identity.",
    }
    return catalog


def _chat_max(catalog, model):
    """Chat max counts only where the live model selector offers it."""
    return (
        catalog["chat"].get("live") is True
        and model.get("offered") is not False
        and model.get("effort_control") == "thinking_level"
        and "max" in model.get("efforts", [])
    )


def _check_one_turn(catalog, selection, wire):
    """A Chat packet longer than the model reads in one turn goes up in parts it summarizes."""
    if selection["backend"] != "chat":
        return
    row = next(
        (m for m in catalog["chat"]["models"] if m.get("id") == selection["model"]),
        {},
    )
    limit = row.get("one_turn_chars")
    if type(limit) is not int or limit < 1:
        return
    # The CLI measures the prompt in JavaScript string units (UTF-16).
    length = len(wire.decode("utf-8").encode("utf-16-le")) // 2
    if length > limit:
        raise M365ResearchError(
            f"Whole transmitted packet is {length} characters; {selection['model']} reads "
            f"{limit} in one Chat turn and would work from a summary of the rest. "
            "Do not truncate: split the action, or select a runtime model with --model."
        )


def _proxy_on_record(url):
    """A proxy URL as the intent records it: scheme, host and path, never credentials."""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError as error:
        raise M365ResearchError(
            "M365_COPILOT_API_PROXY is not a valid URL; unset it for this launch."
        ) from error
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise M365ResearchError(
            "M365_COPILOT_API_PROXY must be an absolute http(s) URL; unset it for this launch."
        )
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc.rsplit("@", 1)[-1], parts.path, "", "")
    )


def _chat_env(accepted):
    """The Chat routing variables set here, each of which must be accepted by name."""
    unknown = sorted(set(accepted) - set(CHAT_ROUTING_ENV))
    if unknown:
        raise M365ResearchError(
            "Unknown --accept-chat-env name: " + ", ".join(unknown) + "."
        )
    present = {}
    for name, harmless in CHAT_ROUTING_ENV.items():
        raw = os.environ.get(name)
        if raw is None or raw.strip().lower() in harmless:
            continue
        if name == "M365_SAVE_HISTORY" and raw != "1":
            continue
        present[name] = (
            _proxy_on_record(raw.strip()) if name == "M365_COPILOT_API_PROXY" else raw
        )
    refused = sorted(set(present) - set(accepted))
    if refused:
        raise M365ResearchError(
            "Set in this environment: "
            + ", ".join(refused)
            + ". Each changes the scenario, transport, parts or proxy that serve a Chat "
            "turn, or keeps it in the user's Copilot history. Unset it for this launch, "
            "or accept it with --accept-chat-env NAME; "
            "accepted values are recorded in the intent."
        )
    return present


def _profile(name):
    profile = PROFILE_ALIASES.get(name, name)
    if profile not in PROFILES:
        raise M365ResearchError("Unknown M365 profile or research role.")
    return profile


def _family(model_id):
    if records._model_family(model_id) is not None:
        return "astra"
    if FABLE.fullmatch(model_id):
        return "fable"
    if OPUS.fullmatch(model_id):
        return "opus"
    return model_id


def select_model(catalog, *, profile="ultra", role="construction", model_id=None):
    profile = _profile(profile)
    if role not in ROLES:
        raise M365ResearchError("Unknown M365 profile or research role.")
    runtime, chat = _catalog(catalog)
    explicit_astra = (
        model_id is not None and records._model_family(model_id) is not None
    )
    explicit_fable = model_id is not None and FABLE.fullmatch(model_id) is not None
    # `ultra` may run a named Fable lane in any role; `max` is Astra only.
    use_fable = profile == "ultra" and (
        explicit_fable
        or (role in {"landscape", "counterexample"} and not explicit_astra)
    )
    if profile == "ultra" and model_id is not None and OPUS.fullmatch(model_id):
        candidates = [
            ("cowork", m)
            for m in runtime
            if m["id"] == model_id
            and "max" in m.get("efforts", [])
            and m.get("available") is not False
        ]
        if not candidates:
            raise M365ResearchError(
                f"The agent runtime doesn't advertise {model_id} at max. Do not downgrade effort or substitute another family."
            )
    elif not use_fable:
        candidates = [
            ("cowork", m)
            for m in runtime
            if records._model_family(m["id"]) is not None
            and "max" in m.get("efforts", [])
            and m.get("available") is not False
            and (model_id is None or m["id"] == model_id)
        ] + [
            ("chat", m)
            for m in chat
            if records._model_family(m["id"]) is not None
            and _chat_max(catalog, m)
            and m.get("available") is not False
            and (model_id is None or m["id"] == model_id)
        ]
        if not candidates:
            raise M365ResearchError(
                "No advertised Astra 6.3/6.2/6 at max. Do not downgrade effort or substitute another family."
            )
        best = max(records._model_family(m["id"]) for _, m in candidates)
        # An unreadable selector leaves a newer Chat Astra unverified, not absent:
        # settling on an older version then would be a quiet downgrade.
        unverified = [
            m["id"]
            for m in chat
            if model_id is None
            and catalog["chat"].get("live") is not True
            and m.get("effort_control") == "unverified"
            and records._model_family(m["id"]) is not None
            and records._model_family(m["id"]) > best
        ]
        if unverified:
            raise M365ResearchError(
                "The live model selector couldn't be read, so Chat support for "
                + ", ".join(unverified)
                + " is unverified. Re-run diagnose, or pin an older version with --model."
            )
        candidates = [
            (backend, m)
            for backend, m in candidates
            if records._model_family(m["id"]) == best
        ]
        # The runtime enforces effort with strict selection; prefer it per version.
        if any(backend == "cowork" for backend, _ in candidates):
            candidates = [item for item in candidates if item[0] == "cowork"]
    else:
        candidates = [
            ("cowork", m)
            for m in runtime
            if FABLE.fullmatch(m["id"])
            and "max" in m.get("efforts", [])
            and m.get("available") is not False
            and (model_id is None or m["id"] == model_id)
        ]
        if not candidates:
            candidates = [
                m
                for m in chat
                if FABLE.fullmatch(m["id"])
                and m.get("available") is not False
                and (
                    m["id"] == model_id
                    if model_id is not None
                    else m["id"] == "claude-fable"
                )
            ]
            if len(candidates) != 1:
                raise M365ResearchError(
                    "No unambiguous Fable route; select one exact advertised model ID."
                )
            fable = candidates[0]
            if catalog["chat"].get("live") is True and fable.get("offered") is False:
                # There the Chat tone answered as another model on every route
                # (cramt/m365-copilot-proxy hypotheses §73 F221).
                raise M365ResearchError(
                    "This account's live model selector doesn't offer Fable, and its Chat route then serves another model. Do not substitute another family."
                )
            max_offered = _chat_max(catalog, fable)
            control = fable.get("effort_control")
            return {
                "host": "m365",
                "backend": "chat",
                "model": fable["id"],
                "reasoning_effort": "max" if max_offered else None,
                "context_tier": None,
                # The catalog's own state: receipts don't relabel it, and a change
                # before launch fails the frozen-selection check.
                "effort_control": control
                if isinstance(control, str) and control.strip()
                else "unexposed",
                "catalog_source": catalog["source"],
                "catalog_observed_at": catalog["observed_at"],
            }
    if len(candidates) != 1:
        raise M365ResearchError(
            "Multiple matching models; select one exact advertised ID."
        )
    backend, model = candidates[0]
    return {
        "host": "m365",
        "backend": backend,
        "model": model["id"],
        "reasoning_effort": "max",
        "context_tier": None,
        "effort_control": "live_catalog"
        if backend == "cowork"
        else model["effort_control"],
        "catalog_source": catalog["source"],
        "catalog_observed_at": catalog["observed_at"],
    }


def _load(folder, project):
    request = records._read_record(folder / "request.json")
    if (
        request.get("format") != FORMAT
        or request.get("project") != project
        or request.get("request_id") != folder.name
    ):
        raise M365ResearchError(f"M365 request identity mismatch: {folder}")
    if type(request.get("sequence")) is not int or request["sequence"] < 1:
        raise M365ResearchError("Invalid request sequence.")
    for filename in ("input.md", "packet.md", "wire.md"):
        records._checked_bytes(
            folder / filename, request[filename.split(".")[0] + "_sha256"]
        )
    for source in request["sources"]:
        if not re.fullmatch(r"S[0-9]{4,}\.txt", source["snapshot"]):
            raise M365ResearchError("Invalid source snapshot path.")
        records._checked_bytes(
            folder / "sources" / source["snapshot"], source["sha256"]
        )
    row = {"request": request, "folder": folder}
    for name in (
        "intent",
        "attempt",
        "launch",
        "completion",
        "failure",
        "assessment",
        "cleanup",
    ):
        path = folder / (name + ".json")
        value = records._read_record(path) if path.exists() else None
        if value and (
            value.get("request_id") != request["request_id"]
            or value.get("packet_sha256") != request["packet_sha256"]
        ):
            raise M365ResearchError(f"Receipt identity mismatch: {path}")
        row[name] = value
    if row["attempt"]:
        if not row["intent"]:
            raise M365ResearchError("A launch attempt lacks its original intent.")
        for stream in ("stdout", "stderr"):
            records._checked_bytes(
                folder / "private" / ("launch." + stream),
                row["attempt"][stream + "_sha256"],
            )
    if row["completion"] and row["failure"]:
        raise M365ResearchError("Conflicting terminal receipts.")
    if row["launch"]:
        if not row["intent"]:
            raise M365ResearchError("A launch receipt lacks its original intent.")
        for stream in ("stdout", "stderr"):
            records._checked_bytes(
                folder / "private" / ("launch." + stream),
                row["launch"][stream + "_sha256"],
            )
        if row["launch"].get("reconciliation_sha256"):
            records._checked_bytes(
                folder / "private" / "reconciliation.json",
                row["launch"]["reconciliation_sha256"],
            )
    if row["completion"]:
        if not row["launch"]:
            raise M365ResearchError("Delivery has no bound invocation.")
        for key in ("agent_id", "message_id"):
            if row["completion"].get(key) != row["launch"].get(key):
                raise M365ResearchError(
                    "Delivery is bound to another service invocation."
                )
        records._checked_bytes(folder / "answer.md", row["completion"]["answer_sha256"])
        records._checked_bytes(
            folder / "delivery.json", row["completion"]["delivery_sha256"]
        )
        _checked_evidence(folder, row["completion"])
    if row["failure"]:
        _checked_evidence(folder, row["failure"])
    if row["assessment"]:
        if not row["completion"]:
            raise M365ResearchError("Assessment requires a delivered result.")
        records._checked_bytes(
            folder / "assessment-input.json", row["assessment"]["assessment_sha256"]
        )
    for path in (folder / "observations").glob("*.json"):
        observation = records._read_record(path)
        if (
            observation.get("request_id") != request["request_id"]
            or observation.get("packet_sha256") != request["packet_sha256"]
            or not re.fullmatch(r"(?:collect|cleanup)-[0-9]+", path.stem)
        ):
            raise M365ResearchError("Invalid observation binding.")
        for stream in ("stdout", "stderr"):
            records._checked_bytes(
                folder / "private" / (path.stem + "." + stream),
                observation[stream + "_sha256"],
            )
    row["status"] = (
        row["failure"]["status"]
        if row["failure"]
        else "assessed"
        if row["assessment"]
        else "delivered"
        if row["completion"]
        else "launched"
        if row["launch"]
        else "launch_unknown"
        if row["intent"]
        else "prepared"
    )
    return row


def _rows(base, project):
    directory = base / "requests"
    rows = (
        [_load(path, project) for path in directory.iterdir() if path.is_dir()]
        if directory.exists()
        else []
    )
    rows.sort(key=lambda row: row["request"]["sequence"])
    if len({row["request"]["sequence"] for row in rows}) != len(rows):
        raise M365ResearchError("Duplicate M365 request sequences.")
    return rows


def _checked_evidence(folder, receipt):
    evidence = receipt["evidence"]
    if not re.fullmatch(
        r"private/(?:(?:launch|collect-[0-9]+)\.(?:stdout|stderr)|reconciliation\.json)",
        evidence,
    ):
        raise M365ResearchError("Invalid evidence path.")
    records._checked_bytes(folder / Path(evidence), receipt["evidence_sha256"])


def prepare(
    *,
    root,
    project,
    catalog,
    prompt,
    action_id,
    profile="ultra",
    role="construction",
    sources=(),
    candidate_file=None,
    scopes=(),
    model_id=None,
    input_revision=None,
    context_mode="continue",
    context_note=None,
    migration_note=None,
    max_packet_bytes=None,
    wave_id=None,
):
    profile = _profile(profile)
    selection = select_model(catalog, profile=profile, role=role, model_id=model_id)
    records._text(prompt, "Bounded assignment")
    records._text(action_id, "Action ID")
    if not sources:
        raise M365ResearchError("Supply the complete required source bodies.")
    if context_mode not in {"continue", "independent", "checkpoint"}:
        raise M365ResearchError("Unknown context mode.")
    if context_mode != "continue" and not context_note:
        raise M365ResearchError("Fresh/rebased context needs an explicit context note.")
    scopes = list(scopes)
    if any(not isinstance(x, str) or not x.strip() for x in scopes) or len(
        set(scopes)
    ) != len(scopes):
        raise M365ResearchError("Scope IDs must be distinct nonempty strings.")
    if role in REVIEW_ROLES and (
        not candidate_file or not scopes or context_mode != "independent"
    ):
        raise M365ResearchError(
            "Independent review needs a frozen candidate, canonical scopes and fresh context."
        )
    if input_revision is not None and (
        type(input_revision) is not int or input_revision < 1
    ):
        raise M365ResearchError("Graph revision must be positive.")
    if max_packet_bytes is not None and (
        type(max_packet_bytes) is not int or max_packet_bytes < 1
    ):
        raise M365ResearchError("Packet admission limit must be positive.")
    candidate = (
        records._absolute_path(candidate_file, strict=True) if candidate_file else None
    )
    paths = list(
        dict.fromkeys(
            records._absolute_path(p, strict=True)
            for p in [*sources, *([candidate] if candidate else [])]
        )
    )
    snapshots = []
    for index, path in enumerate(paths, 1):
        data = path.read_bytes()
        snapshots.append(
            (
                {
                    "id": f"S{index:04d}",
                    "path": str(path),
                    "name": path.name,
                    "sha256": records._digest(data),
                    "bytes": len(data),
                    "snapshot": f"S{index:04d}.txt",
                    "candidate": path == candidate,
                },
                data,
                data.decode("utf-8"),
            )
        )
    base = _base(root, project)
    with records._lock(base):
        rows = _rows(base, project)
        project_dir = base.parent
        prior_backend = (project_dir / "state.json").exists() or (
            project_dir / "native"
        ).exists()
        if prior_backend and not rows and not migration_note:
            raise M365ResearchError(
                "Existing backend records require an explicit migration-note; reconcile old jobs and preserve them."
            )
        pending = [row for row in rows if row["status"] in PENDING]
        if wave_id is None and pending:
            raise M365ResearchError(
                "An existing M365 request is pending; reconcile its actual identity before preparing another."
            )
        if wave_id is not None:
            wave = _load_wave(base, project, wave_id)
            if (
                wave["action_id"] != action_id
                or wave["profile"] != profile
                or wave["input_revision"] != input_revision
            ):
                raise M365ResearchError(
                    "A lane must match its wave's action, profile and graph revision."
                )
            if _wave_launches(base, wave_id):
                raise M365ResearchError(
                    "This wave has been launched; its lanes are fixed. Open a new wave."
                )
            if any(row["request"].get("wave_id") != wave_id for row in pending):
                raise M365ResearchError(
                    "An M365 request outside this wave is pending; reconcile it before adding lanes."
                )
        related = [row for row in rows if row["request"]["action_id"] == action_id]
        if any(row["status"] == "delivered" for row in related):
            raise M365ResearchError(
                "The delivered result needs coordinator assessment, not another model request."
            )
        completed = [row for row in related if row["completion"]]
        boundary = max(
            (
                row["request"]["sequence"]
                for row in completed
                if row["request"]["context_mode"] == "checkpoint"
            ),
            default=0,
        )
        history = (
            [row for row in completed if row["request"]["sequence"] >= boundary]
            if context_mode == "continue"
            else []
        )
        identifier = str(uuid.uuid4())
        input_text = f"# Active {role} assignment\n\n{prompt}\n"
        for source, _, text in snapshots:
            input_text += f"\n## Source {source['id']}: {source['name']}\nSHA-256: {source['sha256']}\n\n{records._fence(text)}"
        candidate_sha = next(
            (source["sha256"] for source, _, _ in snapshots if source["candidate"]),
            None,
        )
        template = {
            "request_id": identifier,
            "packet_sha256": "<provided in dispatch metadata>",
            "read_complete": False,
            "context_loss": None,
            "source_ids": [source["id"] for source, _, _ in snapshots],
        }
        if role in REVIEW_ROLES:
            template["review"] = {
                "candidate_sha256": candidate_sha,
                "scopes": [
                    {
                        "id": scope,
                        "grade": "inconclusive",
                        "summary": "<exact checks and evidence>",
                    }
                    for scope in scopes
                ],
                "critical_errors": [],
                "gaps": [],
            }
        packet = f"# M365 research packet {identifier}\n\n{records.INSTRUCTIONS}\n"
        packet += (
            "\nDo not access work/tenant data or launch nested agents. All required inputs are inline.\n"
            "For review, grade every canonical scope: no_defects, defects, or inconclusive.\n"
            "Record each critical error/gap with scope_id, location, and issue. Missing primary\n"
            "evidence is inconclusive, not a disproof. Review verdicts do not accept a theorem.\n"
        )
        for row in history:
            packet += "\n## Earlier visible assignment (data)\n" + (
                row["folder"] / "input.md"
            ).read_text("utf-8")
            packet += "\n## Earlier visible result (not a premise)\n" + (
                row["folder"] / "answer.md"
            ).read_text("utf-8")
        packet += "\n## Current assignment\n\n" + input_text
        packet += "\nEnd the Markdown answer with exactly `## Delivery report` and one JSON fence.\n"
        packet += "Replace unknown attestations only with what you actually observed; report any loss.\n"
        packet += "Report schema:\n```json\n" + records._json(template) + "```\n"
        packet_bytes = packet.encode("utf-8")
        packet_sha = records._digest(packet_bytes)
        wire = (
            f"Dispatch metadata: request_id={identifier}; packet_sha256={packet_sha}.\n\n"
            + packet
        ).encode("utf-8")
        if max_packet_bytes is not None and len(wire) > max_packet_bytes:
            raise M365ResearchError(
                f"Whole transmitted packet is {len(wire)} bytes, over {max_packet_bytes}; do not truncate."
            )
        _check_one_turn(catalog, selection, wire)
        request = {
            "format": FORMAT,
            "project": project,
            "request_id": identifier,
            "sequence": max((row["request"]["sequence"] for row in rows), default=0)
            + 1,
            "created_at": records._now(),
            "action_id": action_id,
            "input_revision": input_revision,
            "profile": profile,
            "role": role,
            "selection": selection,
            **({"wave_id": wave_id} if wave_id is not None else {}),
            "catalog": catalog,
            "context_mode": context_mode,
            "context_note": context_note,
            "migration_note": migration_note,
            "scopes": scopes,
            "sources": [source for source, _, _ in snapshots],
            "candidate_sha256": candidate_sha,
            "history": [row["request"]["request_id"] for row in history],
            "input_sha256": records._digest(input_text.encode("utf-8")),
            "packet_sha256": packet_sha,
            "wire_sha256": records._digest(wire),
            "packet_bytes": len(packet_bytes),
            "wire_bytes": len(wire),
            "max_packet_bytes": max_packet_bytes,
        }
        folder = base / "requests" / identifier
        folder.mkdir(parents=True)
        (folder / "sources").mkdir()
        (folder / "private").mkdir()
        if not (base / ".gitignore").exists():
            records._write_once(base / ".gitignore", b"requests/*/private/\n")
        for source, data, _ in snapshots:
            records._write_once(folder / "sources" / source["snapshot"], data)
        for filename, data in (
            ("input.md", input_text.encode("utf-8")),
            ("packet.md", packet_bytes),
            ("wire.md", wire),
        ):
            records._write_once(folder / filename, data)
        records._write_record(folder / "request.json", request)
    return {
        "status": "prepared",
        "inference_started_by_recorder": False,
        "request_id": identifier,
        "request_dir": str(folder),
        "packet": str(folder / "packet.md"),
        "wire": str(folder / "wire.md"),
        "packet_sha256": packet_sha,
        "source_ids": template["source_ids"],
        "candidate_sha256": candidate_sha,
        "selection": selection,
        "wire_bytes": len(wire),
        **({"wave_id": wave_id} if wave_id is not None else {}),
    }


def _identity(row):
    return {
        "request_id": row["request"]["request_id"],
        "packet_sha256": row["request"]["packet_sha256"],
    }


def _archive(folder, prefix, result):
    for name, data in (
        ("stdout", result.stdout or b""),
        ("stderr", result.stderr or b""),
    ):
        records._write_once(folder / "private" / (prefix + "." + name), data)


def _attempt(row, result, *, outcome="returned"):
    records._write_record(
        row["folder"] / "attempt.json",
        {
            **_identity(row),
            "at": records._now(),
            "local_outcome": outcome,
            "exit_code": result.returncode if outcome == "returned" else None,
            "stdout_sha256": records._digest(result.stdout or b""),
            "stderr_sha256": records._digest(result.stderr or b""),
        },
    )


def _observe(row, prefix, result):
    directory = row["folder"] / "observations"
    directory.mkdir(exist_ok=True)
    records._write_record(
        directory / (prefix + ".json"),
        {
            **_identity(row),
            "at": records._now(),
            "exit_code": result.returncode,
            "stdout_sha256": records._digest(result.stdout or b""),
            "stderr_sha256": records._digest(result.stderr or b""),
        },
    )


def _bind_launch(row, response, *, reconciliation=None, reason=None):
    request, folder = row["request"], row["folder"]
    agent_id = message_id = None
    if request["selection"]["backend"] != "chat":
        agent_id = records._text(response.get("id"), "Actual M365 task ID")
        message_id = records._text(response.get("message_id"), "Actual M365 message ID")
    receipt = {
        **_identity(row),
        "at": records._now(),
        "agent_id": agent_id,
        "message_id": message_id,
        "backend": request["selection"]["backend"],
        "reported_model": response.get("model") if reconciliation is None else None,
        "reported_effort": response.get("effort") if reconciliation is None else None,
        "settings_provenance": "CLI requested/effective settings; not provider telemetry",
        "stdout_sha256": records._digest(
            (folder / "private" / "launch.stdout").read_bytes()
        ),
        "stderr_sha256": records._digest(
            (folder / "private" / "launch.stderr").read_bytes()
        ),
    }
    if reconciliation is not None:
        records._write_once(folder / "private" / "reconciliation.json", reconciliation)
        receipt["reconciliation_sha256"] = records._digest(reconciliation)
        receipt["reconciliation_reason"] = reason
        receipt["identity_provenance"] = (
            "operator-bound service evidence; not model self-identification"
        )
    records._write_record(folder / "launch.json", receipt)
    return {**receipt, "status": "launched", "mathematical_acceptance": "not_assessed"}


def _failure(row, status, reason, evidence):
    receipt = {
        **_identity(row),
        "at": records._now(),
        "status": status,
        "reason": reason,
        "evidence": evidence,
        "evidence_sha256": records._digest(
            (row["folder"] / Path(evidence)).read_bytes()
        ),
        "agent_id": row["launch"]["agent_id"] if row["launch"] else None,
        "message_id": row["launch"]["message_id"] if row["launch"] else None,
        "mathematical_verdict": None,
    }
    records._write_record(row["folder"] / "failure.json", receipt)
    return receipt


def _cli_contract(client):
    result = client.call(["--usage"])
    if result.returncode:
        raise M365ResearchError(_unavailable(result))
    usage = _result(result, "Installed M365 CLI contract")
    flags = {
        command.get("name"): {flag.get("name") for flag in command.get("flags", [])}
        for command in usage.get("commands", [])
    }
    if (
        "--strict-selection" not in flags.get("agent run", set())
        or "--message-id" not in flags.get("agent status", set())
        or "--verbatim-stdin" not in flags.get("agent run", set())
        or "--verbatim-stdin" not in flags.get("generate", set())
    ):
        raise M365ResearchError(
            "The installed CLI lacks strict selection, exact-message retrieval, or verbatim stdin. Upgrade this adapter before inference."
        )


def _undispatched(row):
    if row["intent"] or row["completion"] or row["failure"]:
        raise M365ResearchError(
            "This request has an invocation or terminal record. Reconcile it; never relaunch."
        )
    return records._checked_bytes(
        row["folder"] / "wire.md", row["request"]["wire_sha256"]
    )


def _preflight(row, fresh, accept_chat_env, wire_data):
    """Recheck one frozen request against the live catalog; nothing is sent.

    `wire_data` is the buffer checksummed before the capability query, so bytes
    changed on disk since then are never what goes out.
    """
    request = row["request"]
    selected = select_model(
        fresh,
        profile=request["profile"],
        role=request["role"],
        model_id=request["selection"]["model"],
    )
    for field in ("backend", "model", "reasoning_effort", "effort_control"):
        if selected[field] != request["selection"][field]:
            raise M365ResearchError(
                "Live capabilities differ from the frozen selection; prepare a newly bound packet."
            )
    _check_one_turn(fresh, selected, wire_data)
    chat_env = _chat_env(accept_chat_env) if selected["backend"] == "chat" else None
    if selected["backend"] == "chat":
        args = ["generate", "--backend", "chat", "-m", selected["model"]]
        if selected["reasoning_effort"]:
            # The CLI rechecks the live selector and refuses rather than lowering it.
            args += ["--effort", selected["reasoning_effort"], "--strict-selection"]
    else:
        args = [
            "agent",
            "run",
            "--backend",
            "cowork",
            "-m",
            selected["model"],
            "--effort",
            selected["reasoning_effort"],
            "--strict-selection",
            "--background",
        ]
    args += ["--stdin", "--verbatim-stdin", "-o", "json", "--agent-mode"]
    return {"selected": selected, "args": args, "chat_env": chat_env, "wire": wire_data}


def _send(row, plan, client, **extra):
    """Write the intent, make exactly one call, then bind or classify its outcome."""
    folder, args = row["folder"], plan["args"]
    intent = {
        **_identity(row),
        "at": records._now(),
        "local_invocation_id": str(uuid.uuid4()),
        "wire_sha256": row["request"]["wire_sha256"],
        "args": args,
        "authorized_calls": 1,
        "selection": plan["selected"],
        **({"chat_env": plan["chat_env"]} if plan["chat_env"] is not None else {}),
        **extra,
    }
    records._write_record(folder / "intent.json", intent)
    try:
        result = client.call(args, input_data=plan["wire"])
    except subprocess.TimeoutExpired as error:
        partial = subprocess.CompletedProcess(
            args, -1, error.stdout or b"", error.stderr or b""
        )
        _archive(folder, "launch", partial)
        _attempt(row, partial, outcome="timeout")
        raise M365ResearchError(
            "The local launch timed out; service liveness is unknown. Preserve this guard and reconcile, not resubmit."
        ) from error
    except OSError as error:
        partial = subprocess.CompletedProcess(args, -1, b"", str(error).encode("utf-8"))
        _archive(folder, "launch", partial)
        _attempt(row, partial, outcome="local_error")
        raise M365ResearchError(
            "Launch failed locally; preserve the guard and establish whether dispatch occurred."
        ) from error
    _archive(folder, "launch", result)
    _attempt(row, result)
    if result.returncode:
        try:
            error = _decode(result.stderr, "CLI error")
        except M365ResearchError:
            error = {}
        chat = plan["selected"]["backend"] == "chat"
        refusals = {"strict_selection_failed"}
        if chat:
            # Only the CLI's Chat effort check raises it, before anything is sent.
            refusals.add("effort_control_unavailable")
        if (
            error.get("code") in refusals
            and result.returncode == 2
            # An HTTP error also exits 2, with its status; a local refusal has none.
            and "status" not in error
        ):
            return _failure(
                row,
                "not_started",
                "The CLI refused the exact model/effort selection before dispatch.",
                "private/launch.stderr",
            )
        if (
            chat
            and error.get("code") in THROTTLE_CODES
            and result.returncode == 1
            and not (result.stdout or b"").strip()
        ):
            # M365, or the turn budget before it, refused the turn: no model work.
            return _failure(
                row,
                "not_started",
                THROTTLE_CODES[error["code"]],
                "private/launch.stderr",
            )
        raise M365ResearchError(
            "CLI launch failed; the preserved invocation remains unknown until reconciled."
        )
    response = _result(result, "Launch response")
    return _bind_launch(row, response)


def launch(
    *,
    root,
    project,
    request_id,
    authorized=False,
    client=None,
    accept_chat_env=(),
):
    if authorized is not True:
        raise M365ResearchError(
            "Launching sends the approved complete packet to M365. Explicit --authorize-m365 is required."
        )
    folder = _folder(root, project, request_id)
    with (
        records._lock(folder.parent.parent),
        records._lock(records._absolute_path(root) / ".m365-dispatch"),
    ):
        row = _load(folder, project)
        wire_data = _undispatched(row)
        if row["request"].get("wave_id"):
            raise M365ResearchError(
                "This request is a wave lane; dispatch it with launch-wave."
            )
        client = client or M365Client()
        _cli_contract(client)
        fresh = diagnose(client=client)
        return _send(row, _preflight(row, fresh, accept_chat_env, wire_data), client)


def reconcile(*, root, project, request_id, evidence_file=None, reason=None):
    folder = _folder(root, project, request_id)
    with records._lock(folder.parent.parent):
        row = _load(folder, project)
        if row["launch"]:
            return row["launch"]
        if not row["intent"] or row["completion"] or row["failure"]:
            raise M365ResearchError(
                "Reconcile only an existing unresolved invocation, never a new submission."
            )
        if evidence_file:
            records._text(reason, "Operator reconciliation reason")
            evidence = records._absolute_path(evidence_file).read_bytes()
            response = _decode(evidence, "Bound service reconciliation evidence")
            if (
                response.get("request_id") != request_id
                or response.get("packet_sha256") != row["request"]["packet_sha256"]
            ):
                raise M365ResearchError(
                    "External reconciliation evidence must bind this exact request and packet."
                )
            for stream in ("stdout", "stderr"):
                if not (folder / "private" / ("launch." + stream)).exists():
                    records._write_once(folder / "private" / ("launch." + stream), b"")
            return _bind_launch(row, response, reconciliation=evidence, reason=reason)
        if not row["attempt"] or row["attempt"]["exit_code"] != 0:
            raise M365ResearchError(
                "No complete successful launch response. Reconcile the existing service job with explicitly bound evidence."
            )
        response = _decode(
            (folder / "private" / "launch.stdout").read_bytes(),
            "Preserved original launch response",
        )
        return _bind_launch(row, response)


def _review(report, request):
    review = report.get("review")
    if (
        not isinstance(review, dict)
        or review.get("candidate_sha256") != request["candidate_sha256"]
    ):
        raise M365ResearchError("Review is missing or bound to another candidate.")
    scopes = review.get("scopes")
    if not isinstance(scopes, list) or any(
        not isinstance(scope, dict) for scope in scopes
    ):
        raise M365ResearchError("Review scope coverage must be an array of objects.")
    ids = [scope.get("id") for scope in scopes]
    if (
        not all(
            isinstance(identifier, str) and identifier.strip() for identifier in ids
        )
        or len(ids) != len(set(ids))
        or set(ids) != set(request["scopes"])
    ):
        raise M365ResearchError("Review must cover every canonical scope exactly once.")
    grades = []
    for scope in scopes:
        grade = scope.get("grade")
        if not isinstance(grade, str) or grade not in {
            "no_defects",
            "defects",
            "inconclusive",
        }:
            raise M365ResearchError("Unknown scoped model grade.")
        records._text(scope.get("summary"), "Scoped review explanation")
        grades.append(grade)
    defects = []
    for key in ("critical_errors", "gaps"):
        findings = review.get(key)
        if not isinstance(findings, list):
            raise M365ResearchError(f"Review {key} must be an array.")
        for finding in findings:
            if (
                not isinstance(finding, dict)
                or finding.get("scope_id") not in request["scopes"]
            ):
                raise M365ResearchError("A finding must name a canonical scope.")
            records._text(finding.get("location"), "Finding location")
            records._text(finding.get("issue"), "Finding explanation")
            defects.append(finding)
    verdict = (
        "defects"
        if defects or "defects" in grades
        else "inconclusive"
        if "inconclusive" in grades
        else "no_defects"
    )
    return {**review, "verdict": verdict}


def _delivery(text, request):
    match = re.search(
        r"\n## Delivery report\s*\n```json\s*\n(.*?)\n```\s*$", text, re.DOTALL
    )
    if not match:
        raise M365ResearchError("A complete final delivery report is missing.")
    report = _decode(match.group(1).encode("utf-8"), "Worker delivery report")
    if (
        report.get("request_id") != request["request_id"]
        or report.get("packet_sha256") != request["packet_sha256"]
    ):
        raise M365ResearchError("Worker report is bound to another source packet.")
    if report.get("context_loss") is True:
        return report, "context_lost"
    if (
        report.get("read_complete") is not True
        or report.get("context_loss") is not False
    ):
        raise M365ResearchError(
            "Unknown, incomplete or lost context cannot be admitted."
        )
    if report.get("source_ids") != [source["id"] for source in request["sources"]]:
        raise M365ResearchError(
            "The report does not attest to every required source body."
        )
    if not text[: match.start()].strip():
        raise M365ResearchError("The delivered argument is empty.")
    if request["role"] in REVIEW_ROLES:
        report["validated_review"] = _review(report, request)
    return report, "delivered"


def _metric(value, *, integer=False):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        return None
    if integer and type(value) is not int:
        return None
    return value


def _chat_reply(folder, invocation):
    """The Chat reply on record: the CLI's own, else one the reconciliation evidence carries."""
    stdout = (folder / "private" / "launch.stdout").read_bytes()
    try:
        return _decode(stdout, "Archived Chat response"), "private/launch.stdout"
    except M365ResearchError:
        if not invocation.get("reconciliation_sha256"):
            raise
    # The CLI prints a Chat reply only when the turn ends, so a lost receipt left
    # none on disk; the operator's evidence may carry it, as `generate -o json` does.
    response = _decode(
        (folder / "private" / "reconciliation.json").read_bytes(),
        "Bound Chat reconciliation evidence",
    )
    if "text" not in response:
        raise M365ResearchError(
            "No Chat reply is on record: the launch was reconciled without one. "
            "Record its evidenced outcome with record-failure; never relaunch it."
        )
    return response, "private/reconciliation.json"


def collect(*, root, project, request_id, wait=False, client=None):
    folder = _folder(root, project, request_id)
    with (
        records._lock(folder.parent.parent),
        records._lock(records._absolute_path(root) / ".m365-dispatch"),
    ):
        row = _load(folder, project)
        if row["completion"] or row["failure"]:
            return row["completion"] or row["failure"]
        if not row["launch"]:
            raise M365ResearchError(
                "No bound service invocation. Reconcile launch uncertainty rather than dispatch again."
            )
        request, invocation = row["request"], row["launch"]
        if invocation["backend"] == "chat":
            response, evidence = _chat_reply(folder, invocation)
            finish_reason = response.get("finish_reason")
            if not isinstance(finish_reason, str) or finish_reason not in {
                "stop",
                "length",
                "content_filter",
                "tool_calls",
                "function_call",
            }:
                return {
                    **_identity(row),
                    "status": "unknown",
                    "agent_id": None,
                    "message_id": None,
                    "mathematical_acceptance": "not_assessed",
                    "note": "Chat termination is unconfirmed; preserve the invocation guard until evidenced reconciliation.",
                }
            completed = finish_reason == "stop"
        else:
            client = client or M365Client()
            args = [
                "agent",
                "status",
                invocation["agent_id"],
                "--message-id",
                invocation["message_id"],
                "-o",
                "json",
                "--agent-mode",
            ] + (["--wait"] if wait else [])
            number = 1 + len(list((folder / "private").glob("collect-*.stdout")))
            prefix = f"collect-{number:04d}"
            result = client.call(args)
            _archive(folder, prefix, result)
            _observe(row, prefix, result)
            response = _result(result, "Bound M365 message retrieval")
            evidence = f"private/{prefix}.stdout"
            if (
                response.get("id") != invocation["agent_id"]
                or response.get("message_id") != invocation["message_id"]
            ):
                raise M365ResearchError(
                    "Retrieved task/message identity differs from the bound invocation."
                )
            if response.get("status") == "failed":
                return _failure(
                    row, "failed", "M365 reported a terminal failed run.", evidence
                )
            if response.get("status") in {"queued", "in_progress"}:
                return {
                    **_identity(row),
                    "status": response["status"],
                    "agent_id": invocation["agent_id"],
                    "message_id": invocation["message_id"],
                    "mathematical_acceptance": "not_assessed",
                }
            completed = response.get("status") == "completed" and not response.get(
                "error"
            )
        text = response.get("text")
        if not completed or not isinstance(text, str) or not text.strip():
            return _failure(
                row,
                "incomplete_delivery",
                "Terminal response is empty, truncated, erroneous or unqualified.",
                evidence,
            )
        for field, expected in (
            ("reported_model", request["selection"]["model"]),
            ("reported_effort", request["selection"]["reasoning_effort"]),
        ):
            if invocation.get(field) not in {None, expected}:
                return _failure(
                    row,
                    "incomplete_delivery",
                    "CLI effective settings differed from the frozen request.",
                    evidence,
                )
        try:
            report, status = _delivery(text, request)
        except M365ResearchError as error:
            return _failure(row, "incomplete_delivery", str(error), evidence)
        if status == "context_lost":
            return _failure(
                row,
                status,
                "Worker reported context loss; no mathematical verdict.",
                evidence,
            )
        observed_model = (
            response.get("model") if invocation["backend"] != "chat" else None
        )
        observed_effort = (
            response.get("effort") if invocation["backend"] != "chat" else None
        )
        if observed_model not in {
            None,
            request["selection"]["model"],
        } or observed_effort not in {None, request["selection"]["reasoning_effort"]}:
            return _failure(
                row,
                "incomplete_delivery",
                "Service-reported model/effort mismatch.",
                evidence,
            )
        # Usage in operator evidence isn't the CLI's report; unknown usage stays null.
        usage = (
            response.get("usage")
            if isinstance(response.get("usage"), dict)
            and evidence != "private/reconciliation.json"
            else {}
        )
        credits = (
            _metric(response.get("credits"))
            if invocation["backend"] != "chat"
            else None
        )
        if credits == 0:
            credits = None
        receipt = {
            **_identity(row),
            "at": records._now(),
            "status": "delivered",
            "agent_id": invocation["agent_id"],
            "message_id": invocation["message_id"],
            "requested": request["selection"],
            "observed_model": observed_model,
            "observed_effort": observed_effort,
            "task_settings": {
                "model": response.get("task_model"),
                "effort": response.get("task_effort"),
                "provenance": "latest task snapshot; not per-message telemetry",
            },
            "usage": {
                "input_tokens": _metric(usage.get("prompt_tokens"), integer=True),
                "output_tokens": _metric(usage.get("completion_tokens"), integer=True),
                "reasoning_tokens": None,
                "credits": credits,
            },
            "context_evidence": "worker/operator attestation; not independent runtime telemetry",
            "model_review": report.get("validated_review"),
            "mathematical_acceptance": "not_assessed",
            "answer_sha256": records._digest(text.encode("utf-8")),
            "delivery_sha256": records._digest(records._json(report).encode("utf-8")),
            "evidence": evidence,
            "evidence_sha256": records._digest((folder / Path(evidence)).read_bytes()),
        }
        if evidence == "private/reconciliation.json":
            receipt["reply_provenance"] = (
                "operator-bound reconciliation evidence; not a CLI capture"
            )
        records._write_once(folder / "answer.md", text.encode("utf-8"))
        records._write_once(
            folder / "delivery.json", records._json(report).encode("utf-8")
        )
        records._write_record(folder / "completion.json", receipt)
        return receipt


def _live_sources_match(request):
    try:
        return all(
            records._digest(records._absolute_path(source["path"]).read_bytes())
            == source["sha256"]
            for source in request["sources"]
        )
    except OSError:
        return False


def assess(*, root, project, request_id, assessment_file):
    folder = _folder(root, project, request_id)
    data = records._absolute_path(assessment_file).read_bytes()
    assessment = _decode(data, "Coordinator assessment")
    with records._lock(folder.parent.parent):
        row = _load(folder, project)
        request = row["request"]
        if not row["completion"]:
            raise M365ResearchError(
                "Assess delivery only after complete source-bound archival."
            )
        if assessment.get("request_id") != request_id:
            raise M365ResearchError("Assessment is bound to another request.")
        if (
            request["candidate_sha256"]
            and assessment.get("candidate_sha256") != request["candidate_sha256"]
        ):
            raise M365ResearchError("Assessment is bound to another candidate.")
        disposition = assessment.get("disposition")
        if not isinstance(disposition, str) or disposition not in {
            "continue",
            "repair",
            "replan",
            "inconclusive",
            "ready_for_human_review",
        }:
            raise M365ResearchError(
                "Unknown coordinator disposition; model results cannot accept a theorem."
            )
        stale_sources = not _live_sources_match(request)
        if stale_sources and disposition not in {"repair", "replan", "inconclusive"}:
            raise M365ResearchError(
                "Live candidate/source bytes changed. Only a non-promoting assessment of the frozen version is allowed."
            )
        records._text(assessment.get("rationale"), "Coordinator rationale")
        review = row["completion"].get("model_review")
        if (
            review
            and review["verdict"] != "no_defects"
            and disposition in {"continue", "ready_for_human_review"}
        ):
            raise M365ResearchError(
                "Defects or inconclusive evidence block promotion; address named obligations first."
            )
        if disposition == "ready_for_human_review" and request["role"] != "synthesis":
            raise M365ResearchError("A scoped review is not a final synthesis.")
        obligation = assessment.get("repair_obligation")
        if disposition == "repair":
            records._text(obligation, "Named repair obligation")
        receipt = {
            **_identity(row),
            "at": records._now(),
            "disposition": disposition,
            "rationale": assessment["rationale"],
            "candidate_sha256": request["candidate_sha256"],
            "assessment_sha256": records._digest(data),
            "mathematical_acceptance": "not_assessed",
            "stale_sources_at_assessment": stale_sources,
            "repair_obligation": obligation if disposition == "repair" else None,
            "publication_gate": "The proof-search coordinator must persist/validate/commit/push/verify before continuing research.",
        }
        if row["assessment"]:
            if row["assessment"]["assessment_sha256"] != receipt["assessment_sha256"]:
                raise M365ResearchError(
                    "Preserve the existing assessment; do not overwrite its disposition."
                )
            return row["assessment"]
        records._write_once(folder / "assessment-input.json", data)
        records._write_record(folder / "assessment.json", receipt)
        return receipt


def _next_roles(rows):
    if not rows:
        return ["landscape", "construction"]
    row = rows[-1]
    if row["failure"]:
        return ["landscape"]
    if not row["assessment"] or not _live_sources_match(row["request"]):
        return []
    disposition = row["assessment"]["disposition"]
    if disposition == "repair":
        related = [
            r for r in rows if r["request"]["action_id"] == row["request"]["action_id"]
        ]
        boundary = max(
            (
                r["request"]["sequence"]
                for r in related
                if r["assessment"]
                and (
                    r["request"]["role"] == "landscape"
                    or r["assessment"]["disposition"] == "replan"
                )
            ),
            default=0,
        )
        obligation = row["assessment"].get("repair_obligation")
        repairs = sum(
            r["assessment"] is not None
            and r["assessment"]["disposition"] == "repair"
            and r["assessment"].get("repair_obligation") == obligation
            and r["request"]["sequence"] > boundary
            for r in related
        )
        return ["landscape"] if repairs >= 2 else ["repair"]
    if disposition == "replan":
        return ["landscape"]
    if disposition in {"inconclusive", "ready_for_human_review"}:
        return []
    role = NEXT_ROLE.get(row["request"]["role"])
    return [role] if role else []


def status(*, root, project):
    base = _base(root, project)
    rows = _rows(base, project)
    waves = []
    for wave in _waves(base, project):
        lanes = [
            row for row in rows if row["request"].get("wave_id") == wave["wave_id"]
        ]
        launches = len(_wave_launches(base, wave["wave_id"]))
        waves.append(
            {
                "wave_id": wave["wave_id"],
                "action_id": wave["action_id"],
                "phase": wave["phase"],
                "profile": wave["profile"],
                "input_revision": wave["input_revision"],
                "launches": launches,
                "lanes": [
                    {
                        "request_id": row["request"]["request_id"],
                        "role": row["request"]["role"],
                        "model": row["request"]["selection"]["model"],
                        "family": _family(row["request"]["selection"]["model"]),
                        "status": row["status"],
                    }
                    for row in lanes
                ],
                "next": _wave_next(wave, lanes, launches > 0),
            }
        )
    return {
        "project": project,
        "backend": "m365",
        "requests": [
            {
                "request_id": row["request"]["request_id"],
                "action_id": row["request"]["action_id"],
                "role": row["request"]["role"],
                "profile": row["request"]["profile"],
                "wave_id": row["request"].get("wave_id"),
                "status": row["status"],
                "selection": row["request"]["selection"],
                "agent_id": row["launch"]["agent_id"] if row["launch"] else None,
                "message_id": row["launch"]["message_id"] if row["launch"] else None,
                "candidate_sha256": row["request"]["candidate_sha256"],
                "stale_sources": not _live_sources_match(row["request"]),
                "receipt_dir": str(row["folder"]),
            }
            for row in rows
        ],
        "waves": waves,
        "next_roles": _next_roles(rows),
        "note": "Local state and advisory role choices only, not liveness, spending authorization or mathematical acceptance. The existing proof graph selects the next bounded action.",
    }


def cleanup(*, root, project, request_id, authorized=False, client=None):
    if authorized is not True:
        raise M365ResearchError(
            "Explicit cleanup authorization is required; deletion can end a remote task."
        )
    folder = _folder(root, project, request_id)
    with (
        records._lock(folder.parent.parent),
        records._lock(records._absolute_path(root) / ".m365-dispatch"),
    ):
        row = _load(folder, project)
        if row["cleanup"]:
            return row["cleanup"]
        if not (row["completion"] or row["failure"]) or not row["launch"]:
            raise M365ResearchError(
                "Cleanup requires a bound terminal invocation and archived result/evidence; unknown work must not be destroyed."
            )
        invocation = row["launch"]
        receipt = {
            **_identity(row),
            "at": records._now(),
            "agent_id": invocation["agent_id"],
            "local_records_preserved": True,
        }
        if invocation["agent_id"]:
            client = client or M365Client()
            result = client.call(
                [
                    "agent",
                    "delete",
                    invocation["agent_id"],
                    "--files",
                    "-o",
                    "json",
                    "--agent-mode",
                ]
            )
            prefix = f"cleanup-{1 + len(list((folder / 'private').glob('cleanup-*.stdout'))):04d}"
            _archive(folder, prefix, result)
            _observe(row, prefix, result)
            response = (
                _decode(result.stdout, "Owned terminal task cleanup")
                if result.returncode == 1
                else None
            )
            already_missing = (
                response is not None
                and response.get("deleted") == []
                and response.get("missing") == [invocation["agent_id"]]
                and response.get("files_deleted", []) == []
            )
            receipt["response"] = (
                response
                if already_missing
                else _result(result, "Owned terminal task cleanup")
            )
            receipt["already_missing"] = already_missing
        else:
            receipt["response"] = {
                "note": "Chat exposes no task cleanup ID; no ID was invented."
            }
        records._write_record(folder / "cleanup.json", receipt)
        return receipt


def record_failure(*, root, project, request_id, outcome, reason, evidence_file):
    if outcome not in {
        "failed",
        "cancelled",
        "context_lost",
        "not_started",
        "incomplete_delivery",
    }:
        raise M365ResearchError(
            "Unknown terminal disposition; unresolved liveness is not a failure verdict."
        )
    folder = _folder(root, project, request_id)
    evidence = records._absolute_path(evidence_file).read_bytes()
    records._text(evidence.decode("utf-8"), "Terminal reconciliation evidence")
    with records._lock(folder.parent.parent):
        row = _load(folder, project)
        if row["completion"] or row["failure"]:
            raise M365ResearchError("A terminal receipt already exists; preserve it.")
        if outcome == "not_started" and row["launch"]:
            raise M365ResearchError(
                "A bound service invocation cannot be called not_started."
            )
        records._text(reason, "Reconciliation reason")
        records._write_once(folder / "private" / "collect-0000.stderr", evidence)
        return _failure(row, outcome, reason, "private/collect-0000.stderr")


# Outcomes after which M365 holds no live or pending work for a request.
ENDED = {"not_started", "failed", "cancelled", "context_lost", "incomplete_delivery"}


def fallback(*, root, project, reason, evidence_file, request_id=None, wave_id=None):
    """Hand work M365 couldn't start to native; never while an outcome is unknown."""
    if (request_id is None) == (wave_id is None):
        raise M365ResearchError("Name one request or one wave.")
    records._text(reason, "Fallback reason")
    evidence = records._absolute_path(evidence_file).read_bytes()
    records._text(evidence.decode("utf-8"), "Fallback evidence")
    base = _base(root, project)
    with records._lock(base):
        wave = None
        if wave_id is not None:
            wave = _load_wave(base, project, wave_id)
            rows = [
                row
                for row in _rows(base, project)
                if row["request"].get("wave_id") == wave_id
            ]
            if not rows:
                raise M365ResearchError("The wave has no lanes.")
        else:
            rows = [_load(_folder(root, project, request_id), project)]
            if rows[0]["status"] in {"delivered", "assessed"}:
                raise M365ResearchError(
                    "This request was delivered; assess it instead of running it again."
                )
        # A launch that may have gone out can still deliver; running it again
        # natively could duplicate the work.
        live = [row for row in rows if row["status"] in {"launch_unknown", "launched"}]
        if live:
            raise M365ResearchError(
                "Not safe to fall back yet: "
                + ", ".join(
                    f"{row['request']['request_id']} is {row['status']}" for row in live
                )
                + ". Collect or reconcile it first; nothing was closed."
            )
        closed = []
        for row in rows:
            if row["status"] == "prepared":
                records._write_once(
                    row["folder"] / "private" / "collect-0000.stderr", evidence
                )
                _failure(
                    row,
                    "not_started",
                    f"Fell back to native before anything was sent: {reason}",
                    "private/collect-0000.stderr",
                )
                closed.append(row["request"]["request_id"])
    rerun = [
        row
        for row in rows
        if row["request"]["request_id"] in closed or row["status"] in ENDED
    ]
    request = rows[0]["request"]
    return {
        "fallback": "native",
        "profile": _profile(request["profile"]),
        "action_id": request["action_id"],
        "input_revision": request["input_revision"],
        **({"wave_id": wave_id, "phase": wave["phase"]} if wave else {}),
        "closed_not_started": closed,
        "run_natively": [
            {
                "request_id": row["request"]["request_id"],
                "role": row["request"]["role"],
                "m365_model": row["request"]["selection"]["model"],
            }
            for row in rerun
        ],
        "kept": [
            row["request"]["request_id"]
            for row in rows
            if row["status"] in {"delivered", "assessed"}
        ],
        "calls_made": sum(1 for row in rows if row["intent"]),
        "mathematical_acceptance": "not_assessed",
        "next": "Run these roles natively with the same profile (native ultra needs Claude Opus on this host; otherwise max), passing the reason as --fallback-note. The action's call ceiling still counts M365 calls already made.",
    }


def _wave_dir(base, wave_id):
    try:
        if str(uuid.UUID(wave_id)) != wave_id:
            raise ValueError("Noncanonical UUID")
    except (ValueError, AttributeError) as error:
        raise M365ResearchError("Use the exact lowercase wave UUID.") from error
    return base / "waves" / wave_id


def _load_wave(base, project, wave_id):
    path = _wave_dir(base, wave_id) / "wave.json"
    if not path.exists():
        raise M365ResearchError(f"Unknown M365 wave: {wave_id}")
    wave = records._read_record(path)
    if (
        wave.get("format") != WAVE_FORMAT
        or wave.get("project") != project
        or wave.get("wave_id") != wave_id
    ):
        raise M365ResearchError(f"M365 wave identity mismatch: {path}")
    return wave


def _wave_launches(base, wave_id):
    return sorted(_wave_dir(base, wave_id).glob("launch-*.json"))


def _waves(base, project):
    directory = base / "waves"
    if not directory.exists():
        return []
    waves = [
        _load_wave(base, project, path.name)
        for path in directory.iterdir()
        if path.is_dir()
    ]
    return sorted(waves, key=lambda wave: wave["created_at"])


def _throttle_env():
    """Lane processes share the account's turn budget; explicit settings win."""
    return {name: os.environ.get(name) or value for name, value in THROTTLE_ENV.items()}


def _native_calls(root, project, action_id):
    """Native workers this action already started count toward the same ceiling."""
    native = records._project_dir(root, project) / "native"
    return sum(
        1
        for row in records._requests(native, project)
        if row["request"]["action_id"] == action_id and row["status"] != "not_started"
    )


def _recent_dispatches(root, hours=24):
    """Invocations this root started recently; each Chat call opens a conversation."""
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    count = 0
    for path in records._absolute_path(root).glob("*/m365/requests/*/intent.json"):
        try:
            started = datetime.fromisoformat(records._read_record(path)["at"])
        except (M365ResearchError, KeyError, TypeError, ValueError):
            started = None
        # An unreadable intent still counts: the guard errs toward fewer calls.
        count += started is None or started >= since
    return count


def _check_review_families(lanes):
    """Two or more reviews of one candidate span two model families."""
    reviews = {}
    for row in lanes:
        request = row["request"]
        # A throttled or refused lane never ran, so it reviewed nothing.
        if request["role"] in REVIEW_ROLES and row["status"] != "not_started":
            reviews.setdefault(request["candidate_sha256"], []).append(
                _family(request["selection"]["model"])
            )
    for families in reviews.values():
        if len(families) > 1 and len(set(families)) < 2:
            raise M365ResearchError(
                "Ultra reviews of one candidate need at least two model families (for example Astra and Fable). A launched wave's lanes are fixed: close its held lanes with record-failure --outcome not_started and open a new wave."
            )


def wave_open(*, root, project, action_id, phase, input_revision=None, note=None):
    # Waves are `ultra`'s alone: `max` sends one request at a time.
    profile = "ultra"
    records._text(action_id, "Action ID")
    if phase not in WAVE_PHASES:
        raise M365ResearchError("Unknown wave phase.")
    if input_revision is not None and (
        type(input_revision) is not int or input_revision < 1
    ):
        raise M365ResearchError("Graph revision must be positive.")
    base = _base(root, project)
    with records._lock(base):
        rows = _rows(base, project)
        related = [row for row in rows if row["request"]["action_id"] == action_id]
        if any(row["status"] == "delivered" for row in related):
            raise M365ResearchError(
                "The delivered result needs coordinator assessment, not another model request."
            )
        if any(row["status"] in PENDING for row in rows):
            raise M365ResearchError(
                "An M365 request or wave lane is pending; finish or reconcile it before opening a wave."
            )
        wave_id = str(uuid.uuid4())
        wave = {
            "format": WAVE_FORMAT,
            "project": project,
            "wave_id": wave_id,
            "created_at": records._now(),
            "action_id": action_id,
            "input_revision": input_revision,
            "profile": profile,
            "phase": phase,
            "note": note,
        }
        directory = _wave_dir(base, wave_id)
        directory.mkdir(parents=True)
        records._write_record(directory / "wave.json", wave)
    return {**wave, "status": "open", "inference_started_by_recorder": False}


def launch_wave(
    *,
    root,
    project,
    wave_id,
    authorized=False,
    max_calls=None,
    max_concurrent=4,
    stagger_seconds=2.0,
    daily_limit=150,
    client=None,
    accept_chat_env=(),
):
    if authorized is not True:
        raise M365ResearchError(
            "Launching a wave sends every prepared lane to M365. Explicit --authorize-m365 is required."
        )
    if type(max_calls) is not int or max_calls < 1:
        raise M365ResearchError(
            "State the action's call ceiling with --max-calls; it covers every M365 call for this action."
        )
    if type(max_concurrent) is not int or not 1 <= max_concurrent <= 8:
        raise M365ResearchError("Concurrent lanes must be between 1 and 8.")
    if type(daily_limit) is not int or daily_limit < 1:
        raise M365ResearchError("The daily call limit must be positive.")
    if not isinstance(stagger_seconds, (int, float)) or not (
        0 <= stagger_seconds <= 60
    ):
        raise M365ResearchError("Stagger lane starts by 0 to 60 seconds.")
    base = _base(root, project)
    with (
        records._lock(base),
        records._lock(records._absolute_path(root) / ".m365-dispatch"),
    ):
        wave = _load_wave(base, project, wave_id)
        rows = _rows(base, project)
        lanes = [row for row in rows if row["request"].get("wave_id") == wave_id]
        if not lanes:
            raise M365ResearchError("The wave has no prepared lanes.")
        if any(row["status"] == "launch_unknown" for row in lanes):
            raise M365ResearchError(
                "A lane's launch is unknown; reconcile it before dispatching the rest."
            )
        ready = [row for row in lanes if row["status"] == "prepared"]
        if not ready:
            raise M365ResearchError("Every lane of this wave has been dispatched.")
        if any(
            row["status"] in PENDING and row["request"].get("wave_id") != wave_id
            for row in rows
        ):
            raise M365ResearchError(
                "An M365 request outside this wave is pending; reconcile it first."
            )
        # One ceiling per action, whichever backend made the calls.
        used = sum(
            1
            for row in rows
            if row["request"]["action_id"] == wave["action_id"] and row["intent"]
        ) + _native_calls(root, project, wave["action_id"])
        if used + len(ready) > max_calls:
            raise M365ResearchError(
                f"This would be call {used + len(ready)} for action {wave['action_id']}, over --max-calls {max_calls}."
            )
        recent = _recent_dispatches(root)
        if recent + len(ready) > daily_limit:
            raise M365ResearchError(
                f"{recent} M365 calls started from this root in the last 24 hours; {len(ready)} more would pass --daily-limit {daily_limit}."
            )
        _check_review_families(lanes)
        buffers = {row["request"]["request_id"]: _undispatched(row) for row in ready}
        client = client or M365Client(env=_throttle_env())
        _cli_contract(client)
        fresh = diagnose(client=client)
        # Every lane is checked before any is sent.
        plans = [
            (
                row,
                _preflight(
                    row, fresh, accept_chat_env, buffers[row["request"]["request_id"]]
                ),
            )
            for row in ready
        ]
        launch_name = f"launch-{len(_wave_launches(base, wave_id)) + 1:04d}"
        authorization = {
            "wave_id": wave_id,
            "at": records._now(),
            "action_id": wave["action_id"],
            "max_calls": max_calls,
            "calls_before": used,
            "max_concurrent": max_concurrent,
            "stagger_seconds": stagger_seconds,
            "daily_limit": daily_limit,
            "lanes": [row["request"]["request_id"] for row, _ in plans],
            "client_env": getattr(client, "env", None),
        }
        records._write_record(
            _wave_dir(base, wave_id) / (launch_name + ".json"), authorization
        )
        throttled = threading.Event()

        def run(row, plan):
            if throttled.is_set():
                return {"status": "held"}
            try:
                outcome = _send(
                    row,
                    plan,
                    client,
                    wave_id=wave_id,
                    wave_launch=launch_name,
                    client_env=getattr(client, "env", None),
                )
            except (M365ResearchError, OSError, UnicodeError) as error:
                # One lane's failure mustn't hide what the others sent. Without its
                # intent the lane never went out and stays prepared.
                sent = (row["folder"] / "intent.json").exists()
                return {
                    "status": "launch_unknown" if sent else "held",
                    "error": str(error) or type(error).__name__,
                }
            if (
                outcome.get("status") == "not_started"
                and outcome.get("reason") in THROTTLE_CODES.values()
            ):
                throttled.set()
            return outcome

        futures = []
        with ThreadPoolExecutor(max_workers=max_concurrent) as pool:
            for index, (row, plan) in enumerate(plans):
                if throttled.is_set():
                    break
                if index and stagger_seconds:
                    time.sleep(stagger_seconds)
                futures.append((row, pool.submit(run, row, plan)))
        outcomes = {
            row["request"]["request_id"]: future.result() for row, future in futures
        }
        results = []
        for row, plan in plans:
            outcome = outcomes.get(row["request"]["request_id"], {"status": "held"})
            results.append(
                {
                    "request_id": row["request"]["request_id"],
                    "role": row["request"]["role"],
                    "model": plan["selected"]["model"],
                    "backend": plan["selected"]["backend"],
                    "status": outcome.get("status"),
                    **({"error": outcome["error"]} if "error" in outcome else {}),
                    **({"reason": outcome["reason"]} if "reason" in outcome else {}),
                }
            )
    unknown = [lane for lane in results if lane["status"] == "launch_unknown"]
    return {
        "wave_id": wave_id,
        "phase": wave["phase"],
        "launch": launch_name,
        "lanes": results,
        "throttled": throttled.is_set(),
        "held": [lane["request_id"] for lane in results if lane["status"] == "held"],
        "unknown": [lane["request_id"] for lane in unknown],
        "errors": [lane["request_id"] for lane in results if "error" in lane],
        "mathematical_acceptance": "not_assessed",
        "note": "Held lanes were never sent; launch the wave again once the throttle lifts or a lane's local error is fixed. Unknown lanes need reconcile, never relaunch.",
    }


def collect_wave(*, root, project, wave_id, wait=False, client=None):
    base = _base(root, project)
    wave = _load_wave(base, project, wave_id)
    lanes = [
        row for row in _rows(base, project) if row["request"].get("wave_id") == wave_id
    ]
    if not lanes:
        raise M365ResearchError("The wave has no lanes.")
    results = []
    for row in lanes:
        request_id = row["request"]["request_id"]
        lane = {
            "request_id": request_id,
            "role": row["request"]["role"],
            "model": row["request"]["selection"]["model"],
        }
        # Only a launched lane has anything new to read.
        if row["status"] != "launched":
            results.append({**lane, "status": row["status"]})
            continue
        try:
            outcome = collect(
                root=root,
                project=project,
                request_id=request_id,
                wait=wait,
                client=client,
            )
        except M365ResearchError as error:
            results.append({**lane, "status": "error", "error": str(error)})
            continue
        results.append({**lane, "status": outcome.get("status")})
    return {
        "wave_id": wave_id,
        "phase": wave["phase"],
        "lanes": results,
        "mathematical_acceptance": "not_assessed",
    }


def _wave_next(wave, lanes, launched):
    if not lanes:
        return "add lanes"
    if not launched or any(row["status"] == "prepared" for row in lanes):
        return "launch"
    if any(row["status"] in {"launch_unknown", "launched"} for row in lanes):
        return "collect"
    if any(row["status"] == "delivered" for row in lanes):
        return "assess"
    dispositions = {
        row["assessment"]["disposition"] for row in lanes if row["assessment"]
    }
    if "replan" in dispositions:
        return "frame"
    if "repair" in dispositions:
        return "repair"
    if not dispositions & {"continue", "ready_for_human_review"}:
        # No lane left a result to build on: run this phase again.
        return wave["phase"]
    return {
        "frame": "draft",
        "draft": "screen",
        "screen": "audit",
        "repair": "screen",
        "audit": "synthesis",
        "synthesis": None,
    }[wave["phase"]]


def _parser():
    parser = argparse.ArgumentParser(
        description="Opt-in M365 research: prepare is model-free; launch authorizes exactly one guarded dispatch."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    discovery = commands.add_parser(
        "diagnose", help="Discover live model/effort capabilities without inference."
    )
    discovery.add_argument("--output", type=Path)
    select = commands.add_parser(
        "select", help="Select an exact role/profile capability without inference."
    )
    select.add_argument("--catalog", type=Path, required=True)
    prepared = commands.add_parser(
        "prepare", help="Freeze complete packets/sources; no model call."
    )
    prepared.add_argument("--catalog", type=Path, required=True)
    for command in (select, prepared):
        command.add_argument(
            "--profile", choices=PROFILES + tuple(PROFILE_ALIASES), default="ultra"
        )
        command.add_argument("--role", choices=ROLES, default="construction")
        command.add_argument("--model", dest="model_id")
    prepared.add_argument("--action-id", required=True)
    prepared.add_argument("--input-revision", type=int)
    prompt = prepared.add_mutually_exclusive_group(required=True)
    prompt.add_argument("--prompt")
    prompt.add_argument("--prompt-file", type=Path)
    prepared.add_argument(
        "--source", dest="sources", action="append", type=Path, default=[]
    )
    prepared.add_argument("--candidate-file", type=Path)
    prepared.add_argument("--scope", dest="scopes", action="append", default=[])
    prepared.add_argument(
        "--context-mode",
        choices=("continue", "independent", "checkpoint"),
        default="continue",
    )
    prepared.add_argument("--context-note")
    prepared.add_argument("--migration-note")
    prepared.add_argument("--max-packet-bytes", type=int)
    prepared.add_argument(
        "--wave", dest="wave_id", help="Add this lane to an open wave."
    )
    opened = commands.add_parser(
        "wave-open", help="Open a wave: parallel lanes for one action and phase."
    )
    opened.add_argument("--action-id", required=True)
    opened.add_argument("--phase", choices=WAVE_PHASES, required=True)
    opened.add_argument("--input-revision", type=int)
    opened.add_argument("--note")
    waved = commands.add_parser(
        "launch-wave",
        help="Authorize one concurrent dispatch of every prepared lane in a wave.",
    )
    waved.add_argument("--wave", dest="wave_id", required=True)
    waved.add_argument("--authorize-m365", dest="authorized", action="store_true")
    waved.add_argument("--max-calls", type=int, required=True)
    waved.add_argument("--max-concurrent", type=int, default=4)
    waved.add_argument("--stagger-seconds", type=float, default=2.0)
    waved.add_argument("--daily-limit", type=int, default=150)
    gathered = commands.add_parser(
        "collect-wave", help="Collect every dispatched lane of a wave; never resubmit."
    )
    gathered.add_argument("--wave", dest="wave_id", required=True)
    gathered.add_argument("--wait", action="store_true")
    launched = commands.add_parser(
        "launch", help="Authorize one dispatch of an already frozen approved packet."
    )
    launched.add_argument("--authorize-m365", dest="authorized", action="store_true")
    for command in (launched, waved):
        command.add_argument(
            "--accept-chat-env",
            dest="accept_chat_env",
            action="append",
            default=[],
            metavar="NAME",
            help="Accept one inherited variable that changes how a Chat turn is served; recorded in the intent.",
        )
    collected = commands.add_parser(
        "collect", help="Read the same bound invocation; never resubmit."
    )
    collected.add_argument("--wait", action="store_true")
    reconciled = commands.add_parser(
        "reconcile", help="Recover a lost launch receipt without another model call."
    )
    reconciled.add_argument("--evidence-file", type=Path)
    reconciled.add_argument("--reason")
    assessed = commands.add_parser(
        "assess",
        help="Record a local coordinator disposition, never theorem acceptance.",
    )
    assessed.add_argument("--assessment-file", type=Path, required=True)
    inspected = commands.add_parser(
        "status", help="Inspect local records and advisory next roles."
    )
    cleaned = commands.add_parser(
        "cleanup", help="Delete only an owned terminal task after archival."
    )
    cleaned.add_argument("--authorize-cleanup", dest="authorized", action="store_true")
    failed = commands.add_parser(
        "record-failure",
        help="Preserve an evidenced terminal outcome; not remote cancellation.",
    )
    failed.add_argument("--outcome", required=True)
    failed.add_argument("--reason", required=True)
    failed.add_argument("--evidence-file", type=Path, required=True)
    fell = commands.add_parser(
        "fallback",
        help="Close what M365 never sent so native can run it; refuses while an outcome is unknown.",
    )
    target = fell.add_mutually_exclusive_group(required=True)
    target.add_argument("--request", dest="request_id")
    target.add_argument("--wave", dest="wave_id")
    fell.add_argument("--reason", required=True)
    fell.add_argument("--evidence-file", type=Path, required=True)
    for command in (
        prepared,
        opened,
        waved,
        gathered,
        launched,
        collected,
        reconciled,
        assessed,
        inspected,
        cleaned,
        failed,
        fell,
    ):
        command.add_argument("--root", type=Path, required=True)
        command.add_argument("--project", required=True)
    for command in (launched, collected, reconciled, assessed, cleaned, failed):
        command.add_argument("--request", dest="request_id", required=True)
    for command in (discovery, launched, collected, cleaned, waved, gathered):
        command.add_argument("--launcher", type=Path)
        command.add_argument("--timeout-seconds", type=int, default=1800)
    return parser


def main(argv=None, *, stdout=None, stderr=None):
    stdout, stderr = stdout or sys.stdout, stderr or sys.stderr
    if hasattr(stdout, "reconfigure"):
        stdout.reconfigure(encoding="utf-8")
    args = vars(_parser().parse_args(argv))
    command = args.pop("command")
    try:
        if command in {
            "diagnose",
            "launch",
            "collect",
            "cleanup",
            "launch-wave",
            "collect-wave",
        }:
            launcher = args.pop("launcher")
            timeout = args.pop("timeout_seconds")
            if timeout <= 0:
                raise M365ResearchError(
                    "Timeout must be positive; a local timeout never cancels remote work."
                )
            args["client"] = M365Client(
                ["node", str(records._absolute_path(launcher, strict=True))]
                if launcher
                else None,
                timeout,
                env=_throttle_env() if command == "launch-wave" else None,
            )
        if command in {"select", "prepare"}:
            args["catalog"] = records._read_json(args["catalog"])
        if command == "prepare":
            prompt_file = args.pop("prompt_file")
            if prompt_file:
                args["prompt"] = (
                    records._absolute_path(prompt_file).read_bytes().decode("utf-8")
                )
        output = args.pop("output", None)
        operation = {
            "diagnose": diagnose,
            "select": select_model,
            "prepare": prepare,
            "launch": launch,
            "collect": collect,
            "assess": assess,
            "status": status,
            "cleanup": cleanup,
            "reconcile": reconcile,
            "wave-open": wave_open,
            "launch-wave": launch_wave,
            "collect-wave": collect_wave,
            "record-failure": record_failure,
            "fallback": fallback,
        }[command]
        result = operation(**args)
        if output:
            path = records._absolute_path(output)
            path.parent.mkdir(parents=True, exist_ok=True)
            records._write_once(path, records._json(result).encode("utf-8"))
        stdout.write(records._json(result))
        # A wave lane whose launch is unknown needs reconciliation, never a rerun;
        # one held back by a local error needs that fixed first.
        return (
            1
            if isinstance(result, dict)
            and (result.get("unknown") or result.get("errors"))
            else 0
        )
    except (
        M365ResearchError,
        OSError,
        UnicodeError,
        subprocess.TimeoutExpired,
    ) as error:
        stderr.write(f"deep-think M365: {error}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
