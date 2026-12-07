# Deep Think

An agent skill for persistent mathematical research: complete source packets,
bounded research roles, durable execution identities, and version-bound
reviews. It preserves candidates, failures, and unresolved gaps without
mistaking a successful model call for a proof.

Use your host's native Astra workers, or explicitly authorize the M365
Fable/Astra workflow. **Preparation is model-free; execution is not.** The
native recorder never calls a model; `m365 launch` does.

## Backends and defaults

| Backend/profile | Execution | Selection policy |
| --- | --- | --- |
| Native (portable default) | Your coding host's native agent capability | Advertised Astra 6.2 before 6; ultra before max; long context when supported |
| M365 `ensemble-ultra` (M365 default) | Installed `m365-copilot-api` | Fable for landscape/counterexample; Astra/max for construction, audit, repair, synthesis |
| M365 `max-strict` | Installed `m365-copilot-api` | Advertised Astra 6.2 before 6 at max for every role |
| Legacy `azure` | Preserved Azure/OpenAI runner | Explicit historical configuration only; never automatic fallback |

`ensemble-ultra` is an orchestration profile, **not an `ultra` provider
effort**. Fable uses runtime/max only when the live catalog advertises it.
Otherwise its Chat route has unexposed effort, recorded as null, not max.
Requested settings, observed settings, and latest task snapshots stay separate.

A project or user may explicitly choose M365 as its default research policy.
Installing this portable skill does not make that choice, authorize spending,
change accounts, or permit silently switching backends when access fails.

## Thinking architectures

These pictures show explicit research orchestration, not model-internal
reasoning. Every return arrow is a coordinator decision within an authorized
budget, not an automatic model loop. Blue denotes Astra/model execution,
purple Fable, gray coordination/records, and amber admission/recovery guards.

### Native

The host runs one capability-checked worker; Python preserves its packet,
actual agent ID, answer, and handoff. Independent audit means a fresh worker.

![Native architecture: frozen sources, host-native Astra execution, bound agent identity, delivery checks and coordinator proof review.](figures/native-architecture.png)

[Editable source](figures/native-architecture.mmd) |
[Mermaid preview](figures/native-architecture.md)

### M365 ensemble-ultra

Fable explores and challenges; Astra constructs, audits, repairs, and
synthesizes. Fable Chat effort remains unknown. Complementary roles are
not a vote, and each call needs its own authorization.

![Ensemble-ultra architecture: Fable landscape and counterexample roles, Astra/max construction and review, immutable requests, scoped assessment and guarded repair.](figures/ensemble-ultra-architecture.png)

[Editable source](figures/ensemble-ultra-architecture.mmd) |
[Mermaid preview](figures/ensemble-ultra-architecture.md)

### M365 max-strict

Every role uses advertised Astra/max. Review independence comes from fresh,
version-bound packets, not a different model label or a continuing session.

![Max-strict architecture: all roles use strictly selected Astra/max, with fresh review context, original-message collection and separate proof acceptance.](figures/max-strict-architecture.png)

[Editable source](figures/max-strict-architecture.mmd) |
[Mermaid preview](figures/max-strict-architecture.md)

### Legacy Azure/OpenAI API

Historical API mode keeps conversation context and a request journal.
Recovery follows the original response ID and resource; an ambiguous
submission is never permission to submit a replacement.

![Legacy API architecture: persistent API context, journaled submission, original-response polling, interruption recovery and coordinator audit.](figures/legacy-api-architecture.png)

[Editable source](figures/legacy-api-architecture.mmd) |
[Mermaid preview](figures/legacy-api-architecture.md)

## Install and prerequisites

Install the complete skill folder, not only `SKILL.md`. For a new user-level
GitHub Copilot installation in Windows PowerShell:

```powershell
git clone https://github.com/andyzengmath/deep-think.git "$HOME\.copilot\skills\deep-think"
```

For project-local Copilot use `.github\skills\deep-think`; Claude Code and
other Agent Skills hosts use their supported `.claude\skills` or
`.agents\skills` locations. Confirm your host's discovery rules. Review and
merge an existing installation rather than overwriting local changes.
Commands below use Windows paths; use `python3` where appropriate.

| Use | Prerequisites |
| --- | --- |
| Native packets and receipts | Python 3.10+ standard library; same-directory hard-link support for atomic records |
| Native execution | An authenticated host that actually exposes the requested Astra model/effort |
| M365 | Python, Node, and an already installed/authenticated [m365-copilot-api](https://github.com/andyzengmath/m365-copilot-api) |
| Sustained proof search | Separate [proof-search](https://github.com/andyzengmath/proof-search) skill and its existing graph |
| Legacy API work | Explicit authorization and `scripts\requirements.txt`; see the legacy guides |

The M365 CLI must support live model discovery, strict runtime selection,
original-message retrieval, and `--verbatim-stdin`. Update it from its own
repository if those capabilities are absent; this skill does not install a
provider or authenticate for you.

## Ask your agent

For the portable native workflow:

> Use deep-think for one bounded mathematical action. Discover the actual
> native Astra capabilities, preserve the complete required sources, and
> separate delivery, independent review, and mathematical acceptance.

For an authorized M365 workflow:

> Use deep-think's M365 ensemble-ultra profile for this investigation. Keep
> its existing transcript root, slug, and proof graph. Select one bounded,
> source-complete role within the authorized budget; reconcile each request
> before choosing another. Do not treat clean model reviews as proof acceptance.

The coordinator follows [SKILL.md](SKILL.md) and
[the research protocol](references/research-protocol.md). A worker executes
only its assigned role; it does not start nested agents or another search loop.

## M365 quickstart

### 1. Discover without inference

Keep the original absolute transcript root and stable project slug:

```powershell
$skill = "$HOME\.copilot\skills\deep-think"
$root = "C:\research\deep-think-transcripts"
$project = "project-slug"

python "$skill\scripts\deep_think.py" m365 diagnose --output "m365-catalog.json"
python "$skill\scripts\deep_think.py" m365 select `
  --catalog "m365-catalog.json" --profile ensemble-ultra --role landscape
```

`diagnose` queries metadata, not a model. Catalog snapshots are immutable at
their chosen path; use a new filename for a later observation. Selection
fails closed if the required runtime model/effort is missing or ambiguous.
Use `--model` only with an exact advertised ID.

### 2. Freeze one complete action

Write the bounded assignment and supply every required full UTF-8 proof/source
body. Record the action and budget in the existing proof graph first:

```powershell
python "$skill\scripts\deep_think.py" m365 prepare `
  --root $root --project $project --catalog "m365-catalog.json" `
  --profile ensemble-ultra --role construction `
  --action-id "root-bridge" --input-revision 12 `
  --prompt-file "bounded-question.md" --source "complete-required-proof.md"
```

Save the returned `request_id`. Repeat `--source` for the full dependency
closure; a summary or graph acceptance label is not a missing proof body.
`prepare` freezes exact source bytes/hashes, input, packet, and wire wrapper.
It makes zero model calls. `--max-packet-bytes` rejects oversized wire input
without clipping; it is not a token counter or model-capacity guarantee.

When changing backends in an existing project, reconcile prior work and
provide an explicit `--migration-note`. Do not create a replacement project.

### 3. Authorize one dispatch, then read that invocation

Only run the launch step with the user's authorization for this backend,
sources, and budget:

```powershell
$request = "<request-uuid-returned-by-prepare>"

python "$skill\scripts\deep_think.py" m365 launch `
  --root $root --project $project --request $request --authorize-m365

python "$skill\scripts\deep_think.py" m365 collect `
  --root $root --project $project --request $request --wait
```

Runtime launch rechecks live capabilities and binds the actual task and
original message IDs. Collection reads that exact message, not the latest
task run. Chat returns synchronously and exposes no retrievable task/message
IDs; those fields remain null. No IDs are invented and no collection step
resubmits research.

On Windows, dispatch uses Node with the installed
`~\.local\share\m365-copilot-api\launch.mjs` to avoid stdin-dropping shell
shims. `--launcher` can select an existing alternative launcher. Frozen wire
bytes use `--stdin --verbatim-stdin`, not a trimming text pipeline.

### 4. Assess locally and preserve the result

Read the complete answer and delivery report. Unknown context completeness,
wrong hashes/IDs, incomplete output, and malformed review coverage block
admission. Worker completeness reports are attestations, not independent
provider telemetry.

Create `assessment.json` using the exact request ID, a rationale, and one
disposition: `continue`, `repair`, `replan`, `inconclusive`, or
`ready_for_human_review`. Include the frozen candidate hash when present;
repair also needs a named `repair_obligation`.

```powershell
python "$skill\scripts\deep_think.py" m365 assess `
  --root $root --project $project --request $request `
  --assessment-file "assessment.json"

python "$skill\scripts\deep_think.py" m365 status --root $root --project $project
```

Only synthesis can become ready for human review, never automatically
accepted. Update and validate the proof graph separately. `status.next_roles`
is advice, not a scheduler, spending authorization, or proof verdict.

After a bound terminal outcome is archived, authorized cleanup may delete
only its owned runtime task and request deletion of its remote files:

```powershell
python "$skill\scripts\deep_think.py" m365 cleanup `
  --root $root --project $project --request $request --authorize-cleanup
```

Local packets, answers, and receipts remain. Unknown or unarchived work cannot
be cleaned up. Chat has no remote task cleanup ID.

## Independent, version-bound reviews

M365 `counterexample` and `audit` require `--candidate-file`, distinct
canonical `--scope` IDs, and `--context-mode independent` with a context note.
Define each scope's exact hypotheses, claim, and required source applications:

```powershell
python "$skill\scripts\deep_think.py" m365 prepare `
  --root $root --project $project --catalog "m365-catalog.json" `
  --profile ensemble-ultra --role audit --action-id "audit-root-bridge" `
  --input-revision 13 --prompt-file "audit-scopes.md" `
  --source "complete-premises.md" --candidate-file "candidate-proof.md" `
  --scope "SCOPE-1" --scope "SCOPE-2" `
  --context-mode independent --context-note "Fresh unprimed candidate audit."
```

Each scope receives `no_defects`, `defects`, or `inconclusive`; errors and
gaps identify their scope, location, and issue. Inaccessible primary evidence
is inconclusive, not a refutation. A clean report applies only to its frozen
candidate/source version. Changed bytes require a new packet and fresh review.
See [the M365 guide](references/m365-backend.md) for complete report and
assessment JSON, named-gap repair, and non-promoting stale-version handling.

## Native workflow

Native remains usable without the M365 CLI or legacy API dependencies.
Observe the execution host's real catalog using the format in
[CONFIGURATION.md](CONFIGURATION.md), then:

```powershell
python "$skill\scripts\deep_think.py" select --catalog "host-catalog.json"
python "$skill\scripts\deep_think.py" prepare `
  --root $root --project $project --catalog "host-catalog.json" `
  --action-id "root-bridge" --input-revision 12 --role construction `
  --prompt-file "bounded-question.md" --source "complete-required-proof.md"
```

Invoke exactly one native worker with the selected model/effort/context tier
and complete packet. Immediately bind its actual returned ID with `attach`.
Read its entire result and archive it with `complete --answer-file ...
--handoff-file ...` using the bound handoff format in CONFIGURATION.md.
Preparation alone is not research; the local UUID is not a native agent ID.
See [host compatibility](references/native-hosts.md) for cross-host handoffs
and limitations when Astra is unavailable.

## Records, interruption, and migration

Keep one project and one authoritative proof graph:

```text
deep-think-transcripts\<project>\
  research-graph.json
  native\requests\<uuid>\...
  m365\requests\<uuid>\...
  <preserved legacy records>
```

Continue with complete archived visible inputs/answers, not hidden reasoning.
An independent audit excludes favorable prior verdicts. Explicit
`--context-mode checkpoint` uses a checked synopsis plus all necessary full
source bodies; it preserves old records rather than silently truncating them.

| Situation | Safe response |
| --- | --- |
| Timeout, missing launch receipt, or lost caller | Preserve unknown status; reconcile the original invocation before another launch |
| M365 launch output preserved but receipt missing | Use `m365 reconcile`; bind exact task/message evidence, never infer IDs |
| Existing result awaiting assessment | Read and assess it locally; do not regenerate it |
| Local decoding, display, or checksum failure | Repair local handling against unchanged artifacts; do not retry inference |
| Terminal failure or context loss | Preserve evidence with `record-failure`; a receipt does not cancel remote work |
| Lock with unexplained ownership | Reconcile ownership; do not delete the lock to force progress |

Native and M365 status inspect local records, not remote liveness. There is
no automatic retry, downgrade, provider failover, or unbounded research loop.
Run M365 calls one at a time; dispatch, collection, and cleanup are serialized
within a transcript root, not across unrelated CLI users.

Preserve legacy contexts, state, transcripts, locks, guards, and journals.
They are not implicitly imported into a new backend. First native preparation
also checks legacy locks and request-only interrupted jobs. Historical API
work remains behind `deep_think.py azure ...`; inspect that installation's
`azure --help` and [legacy guide](references/legacy-azure.md). Bare historical
`ask`/`resume` commands do not silently send work to an API.

## Proof search, privacy, and cost

The separate [proof-search](https://github.com/andyzengmath/proof-search)
coordinator chooses bounded root-relevant actions and controls promotion.
After every completed research update or proof-verification stage:
**persist -> validate -> commit -> push -> verify remote -> continue**.
Publish only reviewed stage paths; a publication failure pauses new research.
Neither model output nor a Git push establishes mathematical truth.

M365 launch may consume the existing account's credits or allowance.
Installation, role recommendations, and a null budget are not authorization.
Metadata discovery is not inference; reported usage stays null when unknown.
Count M365 invocations separately from native runs.

Packets contain full supplied sources and visible history. Send only sources
authorized for the selected backend; exclude credentials, private tenant
material, and nonredistributable content. Raw CLI outputs and catalogs may
contain allowance/account data. Review exact paths before publishing;
ignore rules are not a privacy audit. Worker instructions against tenant
access and nested agents are not a technical permission sandbox.

The workflow draws conceptual inspiration from Rethlas and Xean without
adopting automatic proof promotion or unbounded verification loops; exact
provenance is in [the backend guide](references/m365-backend.md#workflow-provenance).

## Development and reference

Native/M365 recorder tests use the standard library and fake execution
clients; they do not call paid models:

```powershell
python -B -m unittest discover -s tests -p "*research.py"
```

The architecture pictures have editable `.mmd` sources and matching Mermaid
previews in `figures`. With Mermaid CLI installed, re-render a picture with:

```powershell
mmdc -i "figures\ensemble-ultra-architecture.mmd" `
  -o "figures\ensemble-ultra-architecture.png" -b white -s 2 -w 1200
```

For the full suite, install `scripts\requirements.txt` if its dependencies
are missing, then use the existing checks:

```powershell
python -B -m unittest discover -s tests -p "test_*.py"
ruff check .
ruff format --check .
```

[SKILL.md](SKILL.md) is the agent entrypoint.
[CONFIGURATION.md](CONFIGURATION.md) defines native catalogs/handoffs and
backend configuration. [M365 backend](references/m365-backend.md) documents
the complete guarded lifecycle. [Research protocol](references/research-protocol.md)
sets proof standards; [legacy configuration](references/legacy-azure-configuration.md)
covers authorized historical APIs.
