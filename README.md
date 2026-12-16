# Deep Think

**Persistent mathematical research for coding agents.** Give an agent one
hard proof step, counterexample search, or audit. Come back to the exact
sources, the original result, and what's still open.

[Quick start](#quick-start) · [Choose a mode](#choose-a-mode) · [Research protocol](references/research-protocol.md)

![Keep the thread. An example research record connects candidate r12 to a fresh audit and an open gap that becomes the next session's starting point.](figures/research-ledger.svg)

## Quick start

Install the whole skill in a directory your host discovers. For a new
user-level GitHub Copilot installation in PowerShell:

```powershell
git clone https://github.com/andyzengmath/deep-think.git "$HOME\.copilot\skills\deep-think"
```

Use Python 3.10+ and an authenticated host that exposes Astra for native
execution. See [installation and host compatibility](references/native-hosts.md#installation-and-discovery)
for project-local Copilot, Codex, Claude Code, and other hosts. Check
[actual model availability](references/native-hosts.md) before running.

**Try this prompt** with your own candidate and premises:

> Use deep-think to audit the compactness step in `proof.md`. Read the full
> premises in `lemmas.md` and use a fresh worker for this step only. Record
> the exact candidate, the findings, and any gap that remains.

To resume, point your agent at the same project slug and transcript root.
Have it recover any unresolved run before choosing the next action.

## What survives a session

| Record | Why it matters |
| --- | --- |
| **Frozen evidence** | Complete supplied sources, their hashes, and the visible history needed to resume. A summary can't stand in for a missing proof. |
| **A bound result** | The answer and the original worker or service identity when exposed. An ambiguous interruption is a reconciliation problem, not permission to rerun. |
| **Scoped review** | A fresh audit checks the exact candidate and premises without inheriting the constructor's verdict. A changed proof needs a fresh check. |

Preparing a packet makes no model call. A completed run delivers evidence,
not a theorem: the argument still needs to be checked.

## Choose a mode

| Mode | Use it when | Execution policy |
| --- | --- | --- |
| [Native](#native) **· default** | Your coding host exposes Astra. No separate API client needed. | Advertised Astra 6.3, then 6.2, then 6; ultra before max within that model. |
| [M365 ensemble-ultra](#m365-ensemble-ultra) | You want complementary model roles and have authorized M365. | Fable explores and challenges, at max where offered; Astra/max, 6.3 first, constructs, audits, repairs, and synthesizes. |
| [M365 max-strict](#m365-max-strict) | You want one model policy and have authorized M365. | Advertised Astra 6.3, then 6.2, then 6, at max for every role. |
| [Legacy API](#legacy-api) | You need to resume an existing Azure/OpenAI API investigation. | Explicit historical configuration; never an automatic fallback. |

M365 requires an installed, authenticated
[m365-copilot-api](https://github.com/andyzengmath/m365-copilot-api) and Node.
On M365, GPT-6.3 Astra and Fable take `max` as a Chat thinking level. Deep
Think requests it only where `models --live` shows that your account's model
selector offers it, and launch rechecks with `--strict-selection`. An older
CLI without Chat thinking levels keeps Astra roles on the newest Astra the
agent runtime offers at max, and sends Fable Chat no effort. A refused
launch is never retried on another model.
`ensemble-ultra` is the M365 profile default, not a provider effort level.
Each M365 call needs authorization; installing the skill does not authorize
spending or sending sources.

## Thinking architectures

Each diagram shows how one research action is scoped, run, and recovered.
Select a diagram for the full-size view. The coordinator decides what to
do next; a delivered answer doesn't start another call or accept a proof.

### Native

[![Native: freeze a complete packet locally, run one host-native Astra worker, and read the answer tied to its actual agent ID. Check a complete result or reconcile the original run.](figures/native-architecture.svg)](figures/native-architecture.svg)

The host runs the worker; the Python recorder doesn't call a model.
Independent audits start a fresh worker.
[Native walkthrough](SKILL.md#execute-one-native-turn) · [Detailed flow](figures/native-architecture.md)

### M365 ensemble-ultra

[![Ensemble-ultra: freeze one role, route exploration and counterexamples to Fable or construction, audit, repair, and synthesis to Astra/max, then collect and assess the original result.](figures/ensemble-ultra-architecture.svg)](figures/ensemble-ultra-architecture.svg)

Fable's challenge and Astra's audit serve different purposes. They aren't
votes, and each action uses its own frozen packet and authorization.
[M365 walkthrough](references/m365-backend.md#freeze-authorize-collect) · [Detailed flow](figures/ensemble-ultra-architecture.md)

### M365 max-strict

[![Max-strict: freeze one role and its evidence, use advertised Astra/max, then collect the original result and check review scope coverage.](figures/max-strict-architecture.svg)](figures/max-strict-architecture.svg)

The model policy is the same across roles. A fresh, version-bound review
is independent of the construction session, not necessarily a different model.
[Review walkthrough](references/m365-backend.md#fresh-version-bound-review) · [Detailed flow](figures/max-strict-architecture.md)

### Legacy API

[![Legacy API: keep the existing API context, journal before sending, and poll the original response and resource. Archive the completed answer or preserve the failed or unknown attempt.](figures/legacy-api-architecture.svg)](figures/legacy-api-architecture.svg)

A continuation keeps API context. It isn't an independent audit.
[Legacy workflow](references/legacy-azure.md) · [Detailed flow](figures/legacy-api-architecture.md)

## Continue without losing the evidence

- **Keep one project.** Reuse the original absolute transcript root and
  stable slug. Native, M365, and legacy records stay separate. See
  [recovery and migration](SKILL.md#preserve-records-and-migrate-safely)
  before changing backends.
- **Check the run you started.** `status` inspects local records, not remote
  liveness. A missing receipt or local decoding problem is not evidence that
  no worker ran. Reconcile the original invocation before dispatching again.
- **Use one proof graph for sustained work.** The separate
  [proof-search](https://github.com/andyzengmath/proof-search) skill selects
  the next bounded action and checks the mathematics. After a research or
  verification stage, persist, validate, commit, push, and verify the remote
  before continuing. Publish only reviewed stage files.
- **Control what leaves the machine.** Packets contain full supplied sources
  and visible history. Share only authorized material; keep account data and
  raw provider logs out of public evidence.

## Reference

| Looking for | Read |
| --- | --- |
| Agent instructions and native commands | [SKILL.md](SKILL.md) |
| Host catalogs, handoffs, and local recorder | [Configuration](CONFIGURATION.md) |
| M365 commands, independent review, recovery, and cleanup | [M365 backend](references/m365-backend.md) |
| What counts as a checked proof | [Research protocol](references/research-protocol.md) |
| Historical API setup | [Legacy configuration](references/legacy-azure-configuration.md) |

## Development

The [figures](figures/) are editable SVGs. The detailed Mermaid flows live
alongside them.

Run the native/M365 recorder tests with the standard library and fake clients;
no paid models are called:

```powershell
python -B -m unittest discover -s tests -p "*research.py"
```

For the full suite, install `scripts\requirements.txt` if needed, then run:

```powershell
python -B -m unittest discover -s tests -p "test_*.py"
ruff check .
ruff format --check .
```
