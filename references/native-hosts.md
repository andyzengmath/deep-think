# Native host compatibility

The portable components are the Python recorder, source packets, visible
Markdown results, and JSON receipts. Native tool names, selectable models,
efforts, context tiers, agent lifecycle, and usage reporting are host-specific.
Do not invoke another host's tools or call the current conversation an
independent worker.

| Controlling host | Execution and discovery |
| --- | --- |
| Microsoft Copilot in Code | Use its exposed native `task` schema. Set the exact advertised model, reasoning effort, and context tier. Retain the returned agent ID; read that same agent after notification. |
| GitHub Copilot | Use the installed host's native task/custom-agent capability and its documented model catalog. Inspect help/schema for that version. On 22 December 2026 Copilot CLI's `task` tool offered `gpt-6.3-astra` (1.1M-token long context), `claude-opus-5.6`, and `claude-opus-5.5` at `max`, each with a `long_context` tier, and could run several agents in the background at once, which native `ultra` waves need. Reading a finished agent reported its model, which the handoff may record as `observed_model`; it did not report effort, which stays null. A model advertised in Code is not automatically available in another Copilot account or installation. |
| Codex | Load the skill from a supported skill directory and run the same recorder with Python. Use Codex's documented agent mechanism only if it can select the requested Astra model/effort. Do not assume `spawn_agent` accepts a model parameter or that a Codex model is Astra. |
| Claude Code or another compatible agent | Read the same skill and prepare/reconcile the same packets. Inspect that host's actual native agent/model options. Do not translate Copilot identifiers into guessed model names or promise Astra availability. A host with Opus but no Astra can't run `max` or the Astra roles of `ultra`. |

If a host cannot run Astra, graph work, packet preparation, and reconciliation
remain usable. For mathematical execution, hand the unchanged packet to an
authorized Astra-capable Copilot host and record the actual execution host and
returned ID, or use the separately authorized
[M365 backend](m365-backend.md) when already installed. Otherwise ask the user
to authorize another model. Neither handoff nor M365 is automatic CLI/API
fallback; only the reverse is automatic, since M365 falls back to native when
it can't start the work. Never change accounts or install a provider to evade
an availability or quota limit.

For a cross-host handoff, create the catalog from the **execution** host,
preserve the stable project/absolute record root, and give the executor the
complete packet and source closure. Do not launch in both hosts. If records
are moved, transfer the complete checksummed request directory and its bound
history dependencies, not just the latest request. A packet suffices to
execute that frozen request, but continuation also requires the earlier
inputs/answers named in its manifest. Missing or changed dependencies block
continuation until the full history is transferred or an explicit
source-complete checkpoint is prepared. Do not edit the manifest to repair
a path or pretend an ID belongs to another host.

## Installation and discovery

Install the complete skill folder, not only SKILL.md:

- Code/project Copilot: `.github\skills\deep-think`.
- User Copilot: the skill directory supported by that installation, commonly
  `.copilot\skills\deep-think`.
- Codex and other Agent Skills hosts: their supported `.agents\skills`
  location; inspect the installed host's discovery/help.
- Claude Code: its supported `.claude\skills` location.

Use the actual installed folder as `<skill-dir>` in commands. On systems where
the interpreter is named `python3`, substitute it for `python`. All filesystem
operations in the recorder use Python's native path handling.

If named skill activation is stale but the explicitly requested trusted files
exist, read them and report the resolver limitation. Do not launch a paid model
call to refresh skills, bypass access controls, or alter global settings.

## Native worker contract

The coordinator supplies:

1. Exact request UUID, packet path and SHA-256, native model/effort/tier.
2. One selected action, role, scope, stopping condition, and authorized budget.
3. Output paths for a full Markdown answer and a small delivery report.
4. Permission to read the entire frozen packet and write only those outputs.

The worker contract is the same for every lane of an `ultra` wave and for
Astra and Opus alike: each lane is its own worker with its own packet, and
lanes never read each other's outputs.

The worker reads every required body in full, performs the bounded task, and
reports completed/incomplete delivery plus context-loss and input-completeness
observations. It does not guess usage, edit the graph, launch another worker,
or grant source claims because they were previously accepted. If a preview is
truncated, read the remaining ranges; if the full input will not fit, stop.

The coordinator combines this report with the actual native ID/result in the
bound handoff. Some synchronous result displays omit their agent ID; when
there is no usable ID, inspect the native roster/history for the uniquely
matching invocation. Name workers distinctly and retain the request UUID in
their task. An ambiguous match remains unknown, never a reason to relaunch.
If the host exposes no independent context-loss telemetry,
retain that limitation. Do not claim exact stateless reasoning replay or a
lossless model context merely because all source files are archived.

An independent audit starts a fresh worker with the frozen candidate and
essential premises, not the construction worker's favorable verdicts.
Construction, counterexample search, audit, repair, and synthesis are distinct
roles; not every small task needs all of them. A substantive repair needs a
fresh check of the changed dependency closure.
