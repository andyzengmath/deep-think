#!/usr/bin/env python3
"""Record which backend and profile Deep Think uses by default on this machine.

Setup checks what the chosen backend can run now and writes a small preference
file. It never calls a model, and a default is not authorization to spend or
to send sources.
"""

import argparse
import os
import subprocess
import sys
import uuid
from pathlib import Path

import native_research as records

FORMAT = "deep-think-config-v1"
BACKENDS = ("native", "m365")
BUILT_IN = {"default_backend": "native", "default_profile": "max"}
NOTE = (
    "Defaults only: the backend and profile to use when neither the user nor the "
    "repository's instructions name one. Not authorization to spend or to send sources."
)


def config_path(path=None):
    if path is None:
        path = os.environ.get("DEEP_THINK_CONFIG") or (
            Path.home() / ".config" / "deep-think" / "config.json"
        )
    return records._absolute_path(path)


def show(*, config=None):
    path = config_path(config)
    if not path.exists():
        return {
            "configured": False,
            "config": str(path),
            **BUILT_IN,
            "note": "Not set up on this machine, so the built-in default applies. Run setup to choose a backend and profile.",
        }
    value = records._read_record(path)
    if value.get("format") != FORMAT:
        raise records.NativeResearchError(f"Unrecognized Deep Think config: {path}")
    return {"configured": True, "config": str(path), **value}


def _brief(selection):
    keys = ("model", "backend", "reasoning_effort", "context_tier")
    return {key: selection[key] for key in keys if key in selection}


def check_native(catalog, profile):
    """What this host's own workers would run, from its current catalog."""
    astra = records.select_model(catalog, profile=profile, role="construction")
    second = (
        records.select_model(catalog, profile=profile, role="landscape")
        if profile == "ultra"
        else None
    )
    return {
        "host": catalog["host"],
        "observed_at": catalog["observed_at"],
        "astra": _brief(astra),
        "second_family": _brief(second) if second else None,
    }


def check_m365(client, profile):
    """What M365 would run now; `diagnose` reads metadata and makes no model call."""
    import m365_research as m365

    catalog = m365.diagnose(client=client)
    astra = m365.select_model(catalog, profile=profile, role="construction")
    second, warnings = None, []
    if profile == "ultra":
        # Fable first, then the newest Opus the agent runtime lists at max.
        for options in (
            {"role": "landscape"},
            *({"role": "audit", "model_id": opus} for opus in m365.OPUS_IDS),
        ):
            try:
                second = m365.select_model(catalog, profile=profile, **options)
                break
            except m365.M365ResearchError:
                continue
        if second is None:
            warnings.append(
                "No second model family at max: Fable isn't offered and no Opus is on the agent runtime at max. Ultra's Fable roles will refuse; its Astra roles still run."
            )
    return {
        "observed_at": catalog["observed_at"],
        "astra": _brief(astra),
        "second_family": _brief(second) if second else None,
        "warnings": warnings,
    }


def _replace(path, data):
    """Install the whole file at once; unlike a research record, a preference may change."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4()}.tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def setup(*, backend, profile="ultra", catalog=None, config=None, client=None):
    if backend not in BACKENDS:
        raise records.NativeResearchError("Choose the native or m365 backend.")
    if profile not in records.PROFILES:
        raise records.NativeResearchError("Choose the max or ultra profile.")
    if backend == "native" and catalog is None:
        raise records.NativeResearchError(
            "Native setup needs --catalog: a fresh observation of this host's models."
        )
    native = check_native(catalog, profile) if catalog is not None else None
    m365 = None
    if backend == "m365":
        if client is None:
            import m365_research

            client = m365_research.M365Client()
        m365 = check_m365(client, profile)
    value = {
        "format": FORMAT,
        "configured_at": records._now(),
        "default_backend": backend,
        "default_profile": profile,
        "native": native,
        "m365": m365,
        "note": NOTE,
    }
    path = config_path(config)
    _replace(path, records._json(records._seal(value)).encode("utf-8"))
    return {"configured": True, "config": str(path), **value}


def _parser():
    parser = argparse.ArgumentParser(
        prog="deep_think.py setup",
        description="Show or record this machine's default Deep Think backend and profile. Setup checks what can run now; it never calls a model or authorizes spending.",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="Show the current defaults; the same as giving no --backend.",
    )
    parser.add_argument("--backend", choices=BACKENDS)
    parser.add_argument("--profile", choices=records.PROFILES, default="ultra")
    parser.add_argument(
        "--catalog",
        type=Path,
        help="This host's model catalog: required for native, and recorded as the native alternative with m365.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="Config file (default: DEEP_THINK_CONFIG, else ~/.config/deep-think/config.json).",
    )
    parser.add_argument(
        "--launcher",
        type=Path,
        help="m365-copilot-api's launch.mjs, for the M365 check.",
    )
    parser.add_argument("--timeout-seconds", type=int, default=120)
    return parser


def main(argv=None, *, stdout=None, stderr=None):
    stdout, stderr = stdout or sys.stdout, stderr or sys.stderr
    if hasattr(stdout, "reconfigure"):
        stdout.reconfigure(encoding="utf-8")
    args = _parser().parse_args(argv)
    try:
        if args.backend is None:
            result = show(config=args.config)
        elif args.show:
            raise records.NativeResearchError(
                "Use --show alone, or --backend to record new defaults."
            )
        else:
            catalog = records._read_json(args.catalog) if args.catalog else None
            client = None
            if args.backend == "m365":
                import m365_research

                if args.timeout_seconds <= 0:
                    raise records.NativeResearchError("Timeout must be positive.")
                client = m365_research.M365Client(
                    ["node", str(records._absolute_path(args.launcher, strict=True))]
                    if args.launcher
                    else None,
                    args.timeout_seconds,
                )
            result = setup(
                backend=args.backend,
                profile=args.profile,
                catalog=catalog,
                config=args.config,
                client=client,
            )
    except (
        records.NativeResearchError,
        OSError,
        UnicodeError,
        subprocess.TimeoutExpired,
    ) as error:
        stderr.write(f"deep-think setup: {error}\n")
        return 2
    stdout.write(records._json(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
