---
name: deep-think
description: "Run persistent mathematical research with host-native Astra agents by default, or explicitly authorized M365 profiles: max (Astra only) and ultra (parallel Astra/Fable waves). Prefer advertised Astra 6.3, then 6.2, then 6; check actual effort support. Preserve complete source packets, visible history, execution identities, and honest receipts. Use for difficult proofs, open problems, counterexamples, constructions, theory building, or interrupted research. Portable across compatible hosts; availability and proof acceptance are never assumed."
---

# Deep Think

By default, use the controlling host's native research-agent capability, not
Azure OpenAI or an independently authenticated API wrapper. The native Python
recorder prepares immutable packets and reconciles results; it never calls a
model. Explicitly authorized M365 execution is a separate opt-in backend,
not automatic failover. Its `launch` command dispatches one guarded request,
and `launch-wave` one authorized wave of parallel lanes, through the already
installed `m365-copilot-api`. Preparation is never research.

## Start or resume

1. Resolve paths from this skill's own directory. Keep the original absolute
   transcript root and stable project slug, even when the working directory
   changes. Do not initialize a replacement project.
2. Read [the research protocol](references/research-protocol.md). For sustained
   work, use the `proof-search` skill and its existing `research-graph.json`.
   Select one bounded action, exact scope, source closure, and authorized budget.
3. Read [host compatibility](references/native-hosts.md) and
   [configuration](CONFIGURATION.md). Inspect this host's actual model/tool
   catalog before requesting a worker. Prefer **Astra 6.3, then 6.2, then 6**;
   within that model, prefer **ultra, then max**. Request long context when
   advertised. Never invent IDs, effort levels, `pro` flags, or context sizes.
4. Inspect existing receipts with the selected backend's `status`, and
   reconcile any previous agent/session before launching again. A lost caller
   or missing launch receipt does not prove that the request never started.

If you are already the delegated worker, execute your supplied role and scope.
Do not delegate again, start another search loop, or create another packet.

## Explicit M365 profiles

When the user authorizes Microsoft 365 execution, follow
[the M365 backend guide](references/m365-backend.md). Keep the original
project slug and transcript root; M365 records live in a separate `m365`
namespace without replacing native records or the proof graph.

| Profile | Role allocation |
| --- | --- |
| `max` | Advertised Astra 6.3, then 6.2, then 6, at `max` for every role, one request at a time. |
| `ultra` (M365 default) | Parallel **waves** of lanes: GPT-6.3 Astra at `max`, plus a second family at `max`: Fable on Chat where offered, else Opus 5.5 on the agent runtime. By default Fable takes landscape/counterexample and Astra the rest; a lane may name Fable or `opus-5.5` with `--model`. |

The names are profiles, not provider efforts: M365 has no `ultra` effort,
and every lane asks for `max`. `max-strict` and `ensemble-ultra` remain
accepted aliases.
Fable prefers runtime/max when advertised. Fable and Astra use Chat `max`
only where the live model selector offers it; launch rechecks it with
`--strict-selection`, and the receipt keeps it as requested, not observed.
Otherwise Fable Chat sends no effort, recorded as null; never label that
route `max`. Where the live selector doesn't offer Fable at all, the Fable
roles refuse: that Chat tone then serves another model. A Chat launch also
refuses while an inherited `M365_*` routing variable is set; accepting one
(`launch --accept-chat-env NAME`, recorded in the intent) is the user's call.
A packet longer than the Chat model reads in one turn is refused; split the
action rather than truncate.

Discover with `deep_think.py m365 diagnose`, prepare one source-complete
role, then explicitly `launch --authorize-m365`. Fresh counterexample/audit
requests require a frozen candidate and canonical scopes. Read the original
task/message with `collect`; record a local `assess` disposition separately
from theorem acceptance. `status` recommends roles but never dispatches them.
The graph coordinator owns action selection, budgets, and publication gates.

For an `ultra` wave, run `m365 wave-open --phase draft` (or frame, screen,
repair, audit, synthesis), then `prepare --wave ID` once per lane. Then run
`launch-wave --authorize-m365 --max-calls N` to send every lane together
under that ceiling. Use `collect-wave` to read the results, and assess each
lane before the next wave. Keep draft lanes independent. Give each candidate
reviews from at least two model families, and finish with fresh audits.
[The wave protocol](references/m365-backend.md#ultra-waves) gives the
phases, defaults, and stop rules.

## Execute one native turn

Create a small local catalog JSON from the host's actual capabilities, using
the format in CONFIGURATION.md. It is an observation, not an instruction file.
Do not copy a model list from another host or from an old research transcript.

```powershell
python "<skill-dir>\scripts\deep_think.py" select --catalog "host-catalog.json"

python "<skill-dir>\scripts\deep_think.py" prepare `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --catalog "host-catalog.json" --action-id "selected-action" `
  --input-revision 12 --role construction `
  --prompt-file "bounded-question.md" --source "complete-required-proof.md"
```

`prepare` freezes the whole input, source bytes/hashes, selected settings, and
visible history. It returns a request UUID, packet path/hash, and `prepared`.
It makes zero model requests and has no implicit launch, retry, or fallback.
An optional `--max-packet-bytes` enforces a declared byte admission limit;
it is not a token counter or a claim about the model's capacity.

Then invoke **one** native worker with the exact selected model/effort/tier:

- In Code, use the native `task` tool with the exact discovered model,
  reasoning effort, and supported context tier. Use a fresh worker for an
  independent audit; do not copy another host's model identifiers.
- Other hosts must use their own documented native delegation mechanism.
  Model availability is not portable just because the packet is portable.
  If that host cannot select Astra at the requested effort, stop before
  inference and report the missing capability; ask before using another model.

Give the worker the exact request and packet paths, bounded objective, and
output paths. Require reading the **whole** packet, including every needed
source body; use explicit ranges when a file tool truncates a preview.
Require a complete Markdown answer and a delivery report. Permit only the
reads and output writes needed for this role; do not grant blanket shell,
network, editing, or nested-agent permissions. The recorder itself is not
a permission sandbox.

Persist the native ID as soon as the invocation returns one:

```powershell
python "<skill-dir>\scripts\deep_think.py" attach `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --request "<request-uuid>" --agent-id "<actual-native-agent-or-session-id>"
```

For asynchronous workers, use that same ID for notifications and retrieval,
not another launch. For synchronous workers, attach the returned ID before
archiving the answer. If a synchronous result omits the ID, inspect the host's
agent roster/history once and bind the uniquely matching worker, owner, and
request. Do not relaunch to obtain an ID or substitute the local request UUID.
Preserve an ambiguous or lost-ID gap as unknown.

## Reconcile delivery, then assess the mathematics

Read the complete answer and the native completion/error result. The
coordinator binds the worker's report to the returned native ID in a handoff
JSON (see CONFIGURATION.md). Do not manufacture model usage or a no-loss claim.

```powershell
python "<skill-dir>\scripts\deep_think.py" complete `
  --root "C:\research\deep-think-transcripts" --project "project-slug" `
  --request "<request-uuid>" `
  --answer-file "worker-answer.md" --handoff-file "bound-handoff.json"
```

The receipt says **delivered; mathematical acceptance not assessed**.
Unknown observed model/effort/usage stays null. Context completeness is a
worker/operator attestation unless the host supplies independent telemetry;
do not describe it as a provider guarantee. Unknown or reported context loss,
an incomplete answer, or a model/effort mismatch blocks admission.

Now audit the exact argument, source applications, edge cases, and shared
witnesses. Update the proof graph and its evidence, including inconclusive
results. A successful native invocation, high compute setting, or positive
model verdict never promotes a theorem by itself.

## Context and independent roles

Normal continuation includes the complete archived visible inputs and answers
since the last explicit checkpoint. It does not replay hidden reasoning.
Prior verdicts remain data, not proof premises.

- Use `--context-mode independent --context-note "..."` with complete frozen
  candidate proofs and required premises for a fresh audit. Exclude prior
  favorable verdicts. Do not call a follow-up in the construction worker an
  independent reviewer.
- Before exceeding the host's verified usable context, request a bounded
  synthesis, check it, then use `--context-mode checkpoint --context-note "..."`
  with that synopsis **and all necessary full proof/source bodies**. Old
  packets remain intact. This is explicit semantic compression, not exact
  full-history replay and not permission to hide missing premises.
- Any truncation, compaction, reset, unreadable source, or insufficient output
  is an operational failure or incomplete delivery. Preserve it; prepare a
  smaller dependency-closed action only after reconciliation. Never quietly
  shrink a used guard or regenerate completed work to repair local display.

`status` is local inspection, not a liveness query. `record-failure` requires
an explicit terminal outcome and preserved evidence; it does not remotely
cancel work. See CONFIGURATION.md. There is no automatic resubmission.

## Preserve records and migrate safely

Keep native records under the existing
`deep-think-transcripts\<project>\native\requests\<uuid>\`. Each request
contains the full packet, original source snapshots, checksummed manifest,
native launch ID, and terminal delivery or failure evidence. Keep one
coordinator; do not hand-edit protected artifacts or remove an unexplained
lock. Review research content before committing it.

Legacy `state.json`, API contexts, transcripts, locks, guards, and journals
are not rewritten or imported implicitly. A first native packet alongside
legacy state, a lock, or the legacy `requests` directory requires
`--migration-note` and explicit complete sources. A first interrupted API
turn may exist only in that request journal, with no committed state or lock.
Verify prior record integrity and reconcile existing jobs first. An expressly
authorized independent backend change may preserve an old job as unknown;
record why this is not a duplicate and never invent its verdict.

Azure is retained only behind explicit `deep_think.py azure ...` commands
for authorized historical work. See [the legacy guide](references/legacy-azure.md).
It is **not** a fallback when a native model, login, or context is unavailable.
