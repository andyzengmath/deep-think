# Explicit M365 research backend

Use this backend only when the user authorizes Microsoft 365 execution.
It invokes the already installed `m365-copilot-api` using its existing login.
Native execution is the built-in default, and M365's fallback when it can't
start the work ([When M365 can't run](#when-m365-cant-run)). No Azure
fallback, account changes, nested workers, or automatic model loops are
introduced.

## Capabilities and profiles

Discover the current runtime, rather than treating a model alias or successful
answer as capability evidence:

```powershell
python "<skill-dir>\scripts\deep_think.py" m365 diagnose `
  --output "m365-catalog.json"

python "<skill-dir>\scripts\deep_think.py" m365 select `
  --catalog "m365-catalog.json" --profile ultra --role landscape
```

`diagnose` makes a metadata query, not an inference request. The catalog
contains its observation time and separate runtime/Chat rows. Discovery
output is immutable at its selected path; use a new path for a new observation.

| Profile | Landscape/counterexample | Construction/audit/repair/synthesis |
| --- | --- | --- |
| `max` | Astra/max | Astra/max |
| `ultra` | Fable runtime/max if advertised; else Fable Chat at max if the live selector offers it; else Fable Chat with no effort; none where the live selector doesn't offer Fable | Astra/max; a lane may name Fable, or an Opus the agent runtime lists at max (`opus-5.5`, or `opus-5.6` once listed), with `--model` |

`ultra` is the default profile within this opt-in backend; installing
the skill does not change the portable native default or authorize spending.
It runs one request at a time like `max`, or parallel [waves](#ultra-waves).
The names are profiles, not efforts: M365 offers no `ultra` effort, and every
lane asks for `max`. The earlier names `max-strict` and `ensemble-ultra` are
still accepted and stay readable in existing records.
Astra selection prefers advertised 6.3, then 6.2, then 6, and requires `max`.
An ambiguous selection requires `--model` with an exact advertised ID.
Runtime launch rechecks the live catalog and uses `--strict-selection`;
it never translates an alias, lowers effort, or substitutes another family.
`max` cannot use Fable.

On Chat, only GPT-6.3 Astra and Fable take an effort; the CLI sends it as
the web client's thinking level. Under `models --live`, their `efforts` are
the levels this account's model selector offers now, with
`effort_control: "thinking_level"` and a Chat section marked `"live": true`.
Every other Chat model reports `efforts: []` and `unexposed`, and the CLI
rejects `--effort` for it rather than silently ignoring it. `ultra`
names a research orchestration profile, not provider support for an `ultra`
effort or a guarantee of greater compute. No model context tier/capacity is
inferred from a catalog's character window.

A Chat row qualifies for `max` only when that live selector offers it. Astra
then uses Chat for a version the runtime lacks, such as GPT-6.3 Astra, and
Fable uses it when no Fable runtime model is advertised. Launch sends
`generate --effort max --strict-selection`: the CLI rechecks the selector
and refuses before dispatch (`strict_selection_failed`, or
`effort_control_unavailable` from a CLI without Chat efforts), leaving the
request `not_started`. Chat returns no effort telemetry, so the receipt
keeps `max` as the requested setting and the observed effort null. Within
one version the runtime route wins. Without a live `max`, Astra stays off
Chat and Fable Chat sends no effort, recorded as null. The selection keeps a
row's `effort_control` as the catalog gives it, so a change before launch
stops the launch. When the selector can't be read (`"live": false`, rows
`"unverified"`), a newer Chat Astra is unverified rather than absent:
preparation refuses instead of settling on an older version, unless
`--model` names one.

The selector reflects the account: one that isn't offered GPT-6.3 Astra at
`max` gets the newest Astra the runtime offers instead. A refusal at launch
is a failed launch to reconcile and record, never a fallback to an older
version. To use one deliberately, prepare a new request with its exact ID,
such as `--model gpt-6.2-astra`.

An account whose live selector doesn't offer Fable (`offered: false`) gets no
Fable role. On a premium account not billed in Copilot credits, the selector
offered neither Fable nor GPT-6.3 Astra; the Fable Chat tone answered as a GPT
model on every route, and the GPT-6.3 Astra tone answered without reasoning
([proxy hypotheses §73 F221](https://github.com/cramt/m365-copilot-proxy/blob/main/docs/hypotheses.md)).
So `ultra` refuses its Fable roles there rather than run another
family under Fable's name; `max` uses Astra for every role.

**A Chat turn is served the CLI's default way, or refused.** m365-copilot-api
and its in-process proxy also read variables that change how a Chat turn is
served: `M365_SCENARIO` and `M365_LICENSE_TYPE` (the scenario, and so the
model: GPT-6.3 Astra doesn't reason on the included one), `M365_TRANSPORT` and
`M365_WORK_IQ` (StreamHub, whose Work IQ searches the user's own files),
`M365_TURN_CHUNK_BYTES` and `M365_MAX_TURN_PARTS` (whether a long packet goes
whole), `M365_COPILOT_API_PROXY` (another proxy, whose version decides
whether `--effort` reaches the model at all), and `M365_SAVE_HISTORY=1` (the
thread stays in the user's Copilot history; untested, Copilot's memory may
then personalize it). A Chat launch refuses before its
intent while any of them is set to other than the CLI's default; an empty
value counts as set where the CLI reads it so (`M365_TURN_CHUNK_BYTES=` still
splits the packet). `--accept-chat-env NAME` accepts one, and the intent
records each accepted value; a proxy URL must be absolute http(s) and is
recorded as scheme, host and path only. The runtime route reads none of
them. A Chat packet longer than the row's `one_turn_chars` (GPT-6.3 Astra:
2.6M characters) would go up in parts the model works from a summary of, so
`prepare` and `launch` refuse it: split the action, or select a runtime model.

## One bounded action at a time

Use the existing proof-search graph, not a competing M365 graph. The
coordinator chooses one root-relevant action and records its scope, source
closure, success/failure/inconclusive effects, stopping condition, and
authorized budget. Not every investigation needs all roles.

The advisory route is landscape -> construction -> counterexample -> audit
-> synthesis. Construction and repair use Astra/max; adversarial Fable
checks provide a different attack, not a substitute for proof audit.
A defect requires a named repair obligation and fresh scrutiny of the changed
dependency closure. Two repairs of the same obligation since the last
landscape/replan checkpoint recommend a return to landscape. Other obligations
are not collapsed into that count. The graph coordinator may instead park
the route or choose a better root bridge.

`status.next_roles` only recommends actions. It cannot dispatch, spend credits,
accept a theorem, or bypass the graph's publication gate. Each model call
needs explicit launch authorization; the CLI is not a budget ledger.
Outside a wave, run M365 calls one at a time. Dispatch/collection/cleanup are
serialized within the chosen transcript root, not across unrelated roots or
CLI users. The lanes of one authorized wave are the only calls that run
together.

## Ultra waves

A wave is one phase of one action, run as parallel lanes. Each lane is an
ordinary frozen request, with its own packet, intent, bound receipt, and
assessment; only dispatch is shared. Waves always run `ultra`; `max` sends one
request at a time. The phases, lane counts, and stop rules are shared with
native ultra: see [the wave protocol](ultra-waves.md). This section covers
what M365 adds.

Astra lanes use the newest Astra at `max` on either route; when both routes
offer the same version, the agent runtime wins. The second family is Fable
at `max` on Chat, where the live selector offers it. Otherwise, name the
newest Opus the agent runtime lists at `max`: `--model opus-5.5` in December
2026 (Opus 5.6 wasn't on the runtime yet; `opus-5.6` works once it is). Its
Chat route has no effort control. Runtime lanes run as background tasks and
spend Copilot credits on every run: a five-line proof took about 41 in
December 2026. Chat lanes hold a local process for the whole turn.

```powershell
python "<skill-dir>\scripts\deep_think.py" m365 wave-open `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --action-id "selected-action" --input-revision 12 --phase draft

python "<skill-dir>\scripts\deep_think.py" m365 prepare --wave "<wave-uuid>" `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --catalog "m365-catalog.json" --role construction --action-id "selected-action" `
  --input-revision 12 --prompt-file "strategy-a.md" --source "complete-required-proof.md"

python "<skill-dir>\scripts\deep_think.py" m365 launch-wave --wave "<wave-uuid>" `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --authorize-m365 --max-calls 24

python "<skill-dir>\scripts\deep_think.py" m365 collect-wave --wave "<wave-uuid>" `
  --root "C:\research\deep-think-transcripts" --project "project-slug"
```

**What `launch-wave` checks first:**

- It requires `--authorize-m365` and `--max-calls`. The ceiling counts every
  call already made for the action, including native workers, plus this wave.
- `--daily-limit` (default 150) counts the calls this root started in the
  last 24 hours. M365 throttled one account after about 190 new conversations
  in a day.
- Every lane is rechecked against one live catalog before any lane is sent.
- Two or more reviews of the same candidate must come from at least two model
  families. A lane that never started doesn't count.

**How it sends:**

- Up to `--max-concurrent` lanes run at once (default 4, at most 8), with
  starts spaced `--stagger-seconds` apart (default 2).
- Each lane writes its intent before its own process starts and makes
  exactly one call.
- Lane processes run with `M365_AVOID_THROTTLING=1` and `M365_DEBUG=1`, unless
  you set either yourself. All of them then wait on the account's shared turn
  budget: about 100 turns, refilling about 1.6 a minute.

**After a throttle or failure:**

- A lane M365 throttles before the model answers, or that the turn budget
  holds back unsent because it would wait too long, is recorded
  `not_started`, and no further lanes start.
- Lanes that were never sent stay prepared and are reported `held`, with the
  error if a local failure stopped one before its intent was written. Running
  `launch-wave` again later sends only those; `m365 fallback --wave` hands
  them to native instead (below).
- A lane whose outcome is unknown needs `reconcile`, never a rerun.
  `launch-wave` exits 1 when any lane is unknown or reports an error.
- After a wave is launched, its lanes are fixed; open a new wave instead. To
  drop held lanes, for example when a throttled Fable review leaves only Astra
  reviews of a candidate, close each with `record-failure --outcome
  not_started` first.

**Between waves:** one open wave per project, and every delivered lane is
assessed before the next wave opens. `status` lists each wave's lanes, their
model families, and the advised next step: launch, collect, assess, or the
phase to run next. A wave whose lanes all failed or were assessed
`inconclusive` runs its phase again.

## Freeze, authorize, collect

Keep the original absolute transcript root and stable project slug:

```powershell
python "<skill-dir>\scripts\deep_think.py" m365 prepare `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --catalog "m365-catalog.json" --profile ultra --role construction `
  --action-id "selected-action" --input-revision 12 `
  --prompt-file "bounded-question.md" --source "complete-required-proof.md"

python "<skill-dir>\scripts\deep_think.py" m365 launch `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --request "<request-uuid>" --authorize-m365

python "<skill-dir>\scripts\deep_think.py" m365 collect `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --request "<request-uuid>" --wait
```

Repeat `--source` for all required complete UTF-8 bodies. `prepare` preserves
their exact bytes and hashes, the full visible input, selected settings,
packet, and transmitted metadata wrapper. It makes zero model calls.
`--max-packet-bytes` checks the whole transmitted input; it is a byte guard,
not a token counter. An oversized input is rejected, never clipped.
Launch captures a checksummed immutable byte buffer and uses the CLI's
`--stdin --verbatim-stdin` mode, so surrounding whitespace and line endings
are not silently changed. The required flag is checked before invocation.

`launch` writes an immutable intent before starting a subprocess. Runtime
requests use `agent run --background`; the actual task and original message
IDs are bound in `launch.json`. The local UUID is never a service ID.
Chat is synchronous and exposes no retrievable task/message IDs; both remain
null. `collect` reads the original runtime message with `--message-id`, or
archives the already returned Chat result, or the Chat reply its bound
reconciliation evidence carries, without another inference.

On Windows, the dispatcher uses Node with the installed
`~\.local\share\m365-copilot-api\launch.mjs`, bypassing PowerShell shims that
can drop piped stdin. `--launcher` can name an existing alternative launcher.
No files are uploaded separately: complete inputs are inline. Do not include
credentials, private tenant material, or sources the user has not authorized
for this backend. The remote worker is instructed not to access tenant data
or launch nested agents; this is not a technical permission sandbox.

## Fresh, version-bound review

Both `counterexample` and `audit` require a frozen candidate, distinct
canonical scope IDs, and independent context. Define each scope's exact claim,
hypotheses, and required source applications in the assignment/source bodies:

```powershell
python "<skill-dir>\scripts\deep_think.py" m365 prepare `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --catalog "m365-catalog.json" --profile ultra --role audit `
  --action-id "selected-action" --input-revision 13 `
  --prompt-file "audit-scopes.md" --source "complete-premises.md" `
  --candidate-file "candidate-proof.md" --scope "SCOPE-1" --scope "SCOPE-2" `
  --context-mode independent --context-note "Fresh unprimed candidate audit."
```

Independent packets exclude previous assignments and favorable verdicts.
Normal continuation includes complete visible inputs/answers for the same
action since its last explicit checkpoint, not hidden reasoning.
`--context-mode checkpoint --context-note "..."` rebases onto supplied
synopsis and full necessary proof/source bodies; old records remain intact.

The generated packet requires a final `## Delivery report` and one JSON fence:

```json
{
  "request_id": "<exact-request-uuid>",
  "packet_sha256": "<exact-packet-sha256>",
  "read_complete": true,
  "context_loss": false,
  "source_ids": ["S0001", "S0002"],
  "review": {
    "candidate_sha256": "<exact-candidate-sha256>",
    "scopes": [
      {"id": "SCOPE-1", "grade": "no_defects", "summary": "Exact checks and evidence."},
      {"id": "SCOPE-2", "grade": "inconclusive", "summary": "Required primary text unavailable."}
    ],
    "critical_errors": [],
    "gaps": []
  }
}
```

Use the actual request/source IDs from the packet. `review` is required for
review roles, not construction. Every canonical scope must appear exactly
once with `no_defects`, `defects`, or `inconclusive`. Each critical error or
proof gap names `scope_id`, `location`, and `issue`. Findings override clean
grades, but a defective proof does not disprove its theorem. Inaccessible
primary evidence is inconclusive, not a mathematical counterexample.

Missing/malformed coverage, wrong hashes/IDs, incomplete output, or unknown
context completeness blocks delivery admission. Reported context loss is
preserved separately. Completeness remains a worker/operator attestation,
not independent model-context telemetry. A clean scoped report is only a
model review of this exact candidate/source version.

After reading the complete result, freeze a local coordinator assessment:

```json
{
  "request_id": "<exact-request-uuid>",
  "candidate_sha256": "<exact-candidate-sha256-if-present>",
  "disposition": "repair",
  "repair_obligation": "uniform-limit-step",
  "rationale": "The exact unresolved step and why this repair can address it."
}
```

Record it with `m365 assess --root ROOT --project SLUG --request UUID
--assessment-file FILE`. Dispositions are `continue`, `repair`, `replan`,
`inconclusive`, or `ready_for_human_review`. Repair must name an obligation;
defects/inconclusive reviews cannot promote the candidate. Only synthesis
can become ready for human review, and that is still not theorem acceptance.
Changed live candidate/source bytes cannot inherit a clean assessment.
The old frozen version can still receive a non-promoting `repair`, `replan`,
or `inconclusive` disposition, preserving its hash and marking stale sources.
Then prepare a new frozen request and fresh review for the revised bytes.

The proof-search coordinator independently checks the exact argument and
updates the graph. Its **persist -> validate -> commit -> push -> verify
remote** gate applies before further research. Neither `assess` nor a
successful model call performs or certifies that gate.

## Identity, recovery, and record ownership

Records live at `deep-think-transcripts\<project>\m365\requests\<uuid>\`, and
waves at `...\m365\waves\<uuid>\` (`wave.json` plus one `launch-NNNN.json`
authorization per `launch-wave`).
Keep native/legacy records unchanged. A first M365 request alongside them
requires an explicit `--migration-note` after reconciling prior work.
One pending M365 invocation blocks new preparation, except more lanes of the
same open wave; an already delivered same-action result needs assessment,
not regeneration.

Requested settings, per-message observations, latest task snapshots, usage,
model review, coordinator disposition, and mathematical acceptance are
separate. A launch label is not observed service telemetry. Unknown usage
and observed Chat effort/model identity remain null. A missing/unrecognized
Chat finish reason leaves termination unknown and keeps the duplicate/cleanup
guards; text alone is not evidence that a truncated stream ended its
execution.
Latest `task_model`/`task_effort`
do not establish what a historical bound message used.

Keep raw CLI outputs in `private`, sealed by receipts/observation hashes.
Catalogs and raw usage can include account allowance data: do not publish
them blindly or copy them into proof evidence. Review every selected
publishable path; `.gitignore` is not a privacy audit.

A timeout or missing receipt leaves launch unknown, never safe to retry.
`m365 reconcile` can recover a complete preserved launch response without
inference. Otherwise provide `--evidence-file` with the exact request UUID and
packet hash, plus `--reason` documenting the operator's source binding. For a
runtime run the evidence names the actual `id` and `message_id`, and `collect`
reads that message. A Chat turn has neither, and the CLI prints its reply only
when the turn ends, so a launch that timed out or broke off leaves none on
disk: the evidence can carry the reply instead, as `text` with its
`finish_reason`, the fields `generate -o json` prints. `collect` admits that
reply only if its own delivery report names this request and packet hash,
which only the transmitted packet carried, and records it as operator
evidence, not a CLI capture. Ambiguous matches remain unknown.
`record-failure` needs an evidenced terminal outcome; it does not cancel work.
Local format/decoding/display failures are not permission for a new model call.

A Chat thread is temporary by default and never appears in the Copilot
history, so its reply can be recovered there only if the launch ran with
`M365_SAVE_HISTORY=1` accepted. A local timeout (`--timeout-seconds`, default
1800) ends the CLI and its unprinted reply, so give a long max-effort Chat turn
more. With no reply to recover, close the request with `record-failure
--outcome incomplete_delivery` and prepare a new one; recovered text can go
into it as a `--source`, never as a delivery.

After archiving a bound terminal result, `m365 cleanup --authorize-cleanup`
can delete only that owned runtime task and request its files' deletion.
An exact already-missing response is archived without another deletion.
Chat has no task cleanup ID; none is invented. Preserve local packets,
answers, failures, and assessments. Never delete unknown/unarchived work.

## When M365 can't run

M365 falls back to native, never the other way round and never to Azure.
When `diagnose` fails before any request exists, for example on an expired
sign-in, its error says nothing was sent: prepare the action natively. When
a prepared request or wave can't be sent, hand it over:

```powershell
python "<skill-dir>\scripts\deep_think.py" m365 fallback --wave "<wave-uuid>" `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --reason "M365 sign-in expired." --evidence-file "m365-error.txt"
```

`fallback` takes `--request` or `--wave`. It closes each request M365 never
sent as `not_started`, with the evidence; keeps delivered lanes; and lists
the roles to run natively, with the same profile. Throttled and failed
requests are listed too. It refuses, closing nothing, while any request is
`launch_unknown` or `launched`: collect or reconcile those first. A single
delivered request needs assessment, not a rerun. The native requests then
carry `--fallback-note`, and the action's call ceiling still counts the M365
calls already made.

## Workflow provenance

The adaptive search, location-specific defect reports, and targeted repair
borrow concepts from [Rethlas](https://github.com/frenzymath/Rethlas) at
`e7e48a6d30e7f0ddf0ed1909a594a1f0cfe2c2b7`
(generation/verification instructions, verification schema, and failure
analysis skills; Apache-2.0), not its code. This backend does not copy binary
missing-evidence-as-wrong verdicts, unbounded completion loops, automatic
verified-file promotion, or HTTP/WSL infrastructure.

[Xean](https://github.com/andyzengmath/xean-skill) supplies source/edition-bound scopes,
guarded identities, launch-loss reconciliation, complete UTF-8 handling,
and separation of delivery, model report, operator assessment, and proof
acceptance. A separately installed sibling skill is typically
`..\xean\SKILL.md`. This backend does not launch Xean or replace its records.
