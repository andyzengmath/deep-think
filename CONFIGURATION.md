# Backend configuration

## Native default

Native mode needs Python 3.10+ and the controlling host's own authenticated
agent capability. It does not load an env file, install an SDK, read API keys,
authenticate to Azure, change account settings, or start a separate CLI.
Run scripts from the installed skill directory and use an absolute transcript
root. `deep_think.py --help` describes the local recorder.

## Machine setup

`deep_think.py setup` records which backend and profile this machine uses
when neither the user nor the repository's instructions name one. Without
setup, the default is native `max`.

```powershell
python "<skill-dir>\scripts\deep_think.py" setup --show

python "<skill-dir>\scripts\deep_think.py" setup --backend native `
  --profile ultra --catalog "host-catalog.json"
```

Setup first checks what the choice would run now: for native, the catalog
must offer Astra and, for `ultra`, Claude Opus 5.6 or 5.5; for `m365`, it runs
`diagnose`, which reads metadata and makes no model call, and finds the Astra
route and a second family. A failed check writes nothing. With `--backend
m365`, a `--catalog` also records native as the checked alternative.

The file is `~/.config/deep-think/config.json`, or the path in
`DEEP_THINK_CONFIG` or `--config`. It holds the default backend and profile,
the models each check found, and when; running setup again replaces it. The
recorder never reads it: the agent reads it with `setup --show` and passes
explicit flags. A default authorizes no spending and no sending of sources.

## Capability selection

Write a local JSON observation of the current host's actual tool/schema or
documented model catalog:

```json
{
  "host": "copilot-cli",
  "source": "Current native task tool model and reasoning schema",
  "observed_at": "2026-12-22T16:00:00Z",
  "models": [
    {
      "id": "gpt-6.3-astra",
      "reasoning_efforts": ["xhigh", "max"],
      "context_tiers": ["default", "long_context"],
      "available": true
    },
    {
      "id": "claude-opus-5.6",
      "reasoning_efforts": ["xhigh", "max"],
      "context_tiers": ["default", "long_context"],
      "available": true
    },
    {
      "id": "claude-opus-5.5",
      "reasoning_efforts": ["xhigh", "max"],
      "context_tiers": ["default", "long_context"],
      "available": true
    }
  ]
}
```

This is a dated example, not universal availability. Use the actual observation
time and exact IDs on each host. Preserve policy-disabled entries as
`available: false`. Never infer `ultra` from `max`, or Astro/Astra names from a
display label. The selector recognizes the exact Astra model suffixes
`gpt-6.3-astra`, `gpt-6.2-astra`, `gpt-62-astra`, and `gpt-6-astra`, and the
Claude Opus suffixes `claude-opus-5.6`, `opus-5.6`, `claude-opus-5.5`, and
`opus-5.5`, with optional advertised provider prefixes. Unknown aliases need
qualification, not guessed launches.

Selection is model-first (6.3, then 6.2, then 6), then effort (`ultra`
before `max`), then advertised long context. If neither effort is supported,
it fails rather than using `high`/`xhigh` or another family. An older version
is used only when no newer one is advertised, available, and offers `ultra`
or `max`. When multiple providers advertise
the preferred version, use `--model` with the exact authorized catalog ID.
No maximum output-token value or Azure `pro` setting is invented.

`--profile max` (the default) selects Astra for every role. `--profile ultra`
selects the newest Claude Opus, 5.6 then 5.5, for landscape and
counterexample unless `--model` names a model, and Astra otherwise; `--model`
may name either family or a specific Opus. Opus follows the same effort and
context rules, and 5.5 runs only when no 5.6 is offered at `ultra` or `max`.
Where no Opus is offered, those roles fail instead of using Astra or another
model. `max` refuses a named Opus. The receipt records the profile and family.

The catalog is supplied evidence. The recorder cannot query every host or
establish that a stale catalog remains available. The host must enforce the
selection when invoking the worker and report any refusal or downgrade.

## Commands and durable lifecycle

| Command | Effect |
| --- | --- |
| `setup [--show]` | Show or record this machine's default backend and profile; no inference. |
| `select --catalog FILE` | Choose advertised settings; no research or inference. |
| `prepare ...` | Freeze complete source and visible-history packet; no inference. |
| `wave-open ...` | Open an `ultra` wave of parallel lanes for one action and phase. |
| `prepare --wave ID ...` | Add a lane; review lanes need `--candidate-file` and independent context. |
| `freeze-wave --wave ID --max-calls N` | Fix and check the lanes; list each lane's worker settings. No inference. |
| Native host delegation | The only mathematical execution step. Bind one request UUID to one invocation. |
| `attach --request UUID --agent-id ID ...` | Record the actual returned native ID. A wave lane must be frozen first. |
| `status --project SLUG --root ROOT` | Check local identities/checksums and waves; does not infer remote liveness. |
| `complete ...` | Preserve delivered answer and its bound handoff; not mathematical acceptance. |
| `record-failure ...` | Preserve an evidenced terminal disposition; does not cancel a worker. |

`freeze-wave` counts this action's earlier native requests, except those
closed as `not_started`, and its calls on M365, plus the wave's lanes against
`--max-calls`. Wave records live at `<project>\native\waves\<uuid>\`
(`wave.json`, then `frozen.json` with the lanes and ceiling). Repeating
`freeze-wave` shows the same lanes and never adds one. When native runs work
M365 couldn't start, `prepare` and `wave-open` record why with
`--fallback-note`.

Every project operation needs `--project` and should use the original absolute
`--root`. An omitted root uses `DEEP_THINK_TRANSCRIPTS_ROOT` or the current
directory's `deep-think-transcripts`; omission is unsuitable for a moved
workspace. The Python recorder uses only the standard library.

Request preparation is built outside the visible request collection and
published by a same-filesystem directory rename only after all artifacts
are written. Receipts and other write-once files are flushed to temporary
files and installed atomically without replacing an existing artifact.
This needs same-directory hard-link support; unsupported filesystems report
an error instead of falling back to unsafe final-file writes. Interrupted
unpublished staging files are not completed requests or evidence of inference.
These guarantees cover process/write interruption, not all power-loss or
network-filesystem durability behavior.

A prepared packet without an attached ID is `prepared_or_launch_unknown`:
the host may have launched before the coordinator lost control. New
continuation is blocked until reconciliation. An explicitly independent
different action can prepare a separate source-complete packet without
claiming the old invocation is resolved. This is not spending authorization.

Example terminal reconciliation:

```powershell
python "<skill-dir>\scripts\deep_think.py" record-failure `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --request "<request-uuid>" --outcome context_lost `
  --reason "Host returned a terminal context-loss error; original job reconciled." `
  --evidence-file "original-host-error.txt"
```

Allowed terminal outcomes are `failed`, `cancelled`, `context_lost`, and
`not_started`. The last requires proof of no invocation and cannot be used
after an ID is attached. Unknown liveness is not a terminal outcome. Only the
host can establish native completion/cancellation; a recorder receipt is an
operator record, not a service attestation.

## Delivery handoff

Preserve the worker's original Markdown and report. After reading the native
result, the coordinator creates a bound handoff such as:

```json
{
  "request_id": "<exact-prepared-uuid>",
  "packet_sha256": "<exact-prepared-sha256>",
  "agent_id": "<actual-returned-native-id>",
  "delivery_status": "completed",
  "read_complete": true,
  "context_loss": false,
  "observed_model": null,
  "observed_effort": null,
  "usage": null
}
```

Use `read_complete: true` and `context_loss: false` only when supported by
the worker's report and any available host events. If completeness is unknown,
do not complete the request. Record observations independently of requested
settings; null is correct when the host does not expose them. An observed
different family, provider, or version, or a nonrequested effort, is
rejected. Accepted usage
keys are `input_tokens`, `output_tokens`, `reasoning_tokens`, and `native_turns`;
each measurement is a nonnegative integer or null.

The final receipt separately records requested settings, observed settings,
unknown usage, and the limited provenance of the context attestation. Keep
the host result as evidence if telemetry is available. Do not substitute
model self-identification for host metadata.

## Explicit M365 backend

M365 mode needs the already installed, authenticated `m365-copilot-api` CLI
and Node. Nothing falls back to it, and it doesn't change accounts; setup can
make it a machine's default. When it can't start the work, native takes over
(see [When M365 can't run](SKILL.md#when-m365-cant-run)): `m365 fallback`
closes the requests M365 never sent and refuses while an outcome is unknown.
All commands start with `deep_think.py m365`; see
[the complete lifecycle and report formats](references/m365-backend.md).

`diagnose` queries the live catalog without inference. `select` and `prepare`
are model-free; `launch --authorize-m365` sends exactly one frozen request.
Runtime selection uses an exact advertised ID, `max`, and
`--strict-selection`, checking live support again before dispatch. There is
no alias translation, lower-effort fallback, or invented context tier.

`ultra` is the M365 profile default. It runs single requests (Fable for
landscape/counterexample, Astra/max for construction/audit/repair/synthesis)
or parallel waves (`wave-open`, `prepare --wave`,
`launch-wave --authorize-m365 --max-calls N`, `collect-wave`). Any `ultra`
request or lane may name Fable, or an Opus the agent runtime lists at max:
`--model opus-5.5` in December 2026, and `opus-5.6` once the runtime lists it.
`max` uses Astra/max throughout, one request at a time,
and never runs waves. `max-strict` and `ensemble-ultra` remain accepted aliases.
On Chat, only GPT-6.3 Astra and Fable take an effort,
sent as the web client's thinking level. A Chat row qualifies for `max` only
when the catalog's Chat section is live (`"live": true`, read from the
account's model selector) and the row lists `max`. Launch then passes
`--effort max --strict-selection`, and the receipt keeps that effort as
requested, not observed. Otherwise Fable Chat sends no effort and records it
as null, and an Astra version is not used on Chat. Within one version the
runtime route wins. Where the live selector doesn't offer Fable
(`offered: false`), the Fable roles refuse: that Chat tone answered as
another model there. Chat launches also refuse inherited `M365_*` routing
variables until each is accepted with `--accept-chat-env NAME`, and packets
longer than the row's `one_turn_chars`; see the
[M365 backend guide](references/m365-backend.md).

M365 operations require the original absolute `--root`. On Windows the
dispatcher invokes the installed `launch.mjs` with Node so piped UTF-8 is
not lost by a PowerShell shim. The CLI must support `--verbatim-stdin` so
frozen wire bytes are not trimmed. `--launcher` can name another installed
launcher; it is not an account or backend fallback.

## Legacy API runner

The repository's existing Azure/OpenAI implementation, sign-in methods, and
regression tests remain available. Access the preserved API runner deliberately:

```powershell
python "<skill-dir>\scripts\deep_think.py" azure --help
```

The `azure` prefix retains the previous runner's OpenAI option as well; it is
an explicit legacy selector, not a native fallback. Existing API callers of
the legacy Python functions are unchanged. Historical
shell commands need `azure` before their subcommand; a bare `ask` now fails
before authentication instead of silently sending research to Azure. Legacy
configuration is in [the archived guide](references/legacy-azure-configuration.md).
Legacy installations can have different recovery commands; inspect that
copy's `azure --help`. Never overwrite its protected state to match another
implementation, and never invoke its fallback routes for a native failure.
