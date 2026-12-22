# Deep Think

**Persistent mathematical research for coding agents.** Give an agent one
hard proof step, counterexample search, or audit. Come back to the exact
sources, the original result, and what's still open.

[Quick start](#quick-start) · [Choose a mode](#choose-a-mode) · [Models](#models) · [Run ultra](#run-ultra) · [Interactive explorer](https://andyzengmath.github.io/deep-think/) · [Research protocol](references/research-protocol.md)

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

**Set up once per machine.** Ask your agent:

> Set up deep-think on this machine.

It checks which models your agent offers and whether M365 is installed, asks
which to use by default, and records the choice with `deep_think.py setup`.
Without M365, a host that offers GPT-6.3 Astra and Claude Opus 5.6 gets
native `ultra`. Setup only sets a default: your request can name another
mode, and spending still needs your go-ahead.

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

## Interactive explorer

[![Animated preview: a native clean run moves from Select to Complete while its request records appear one by one, and the ledger keeps delivery, model review, coordinator, and mathematical acceptance separate.](figures/explorer-preview.gif)](https://andyzengmath.github.io/deep-think/)

[Open the explorer](https://andyzengmath.github.io/deep-think/) to step
through four scenarios on native or M365: a clean run, a lost receipt, lost
context, and an audit that finds a gap. Select any record to read it. Its
[model picker](https://andyzengmath.github.io/deep-think/#picker) mirrors the
selection rules in `native_research.py` and `m365_research.py`: change a
catalog and see what runs, and why. The explorer is one file,
[docs/index.html](docs/index.html), and works offline; online, it loads its
typefaces from Google Fonts.

## Choose a mode

| Mode | Use it when | Models |
| --- | --- | --- |
| [Native max](#native-max) **· default** | Your coding host exposes Astra. No separate API client needed. | Your host's newest Astra at its highest effort, one worker at a time. |
| [Native ultra](#native-ultra) | Your host also offers Claude Opus 5.6 (or 5.5), and you want the most compute without M365. | Parallel waves of your host's own workers: GPT-6.3 Astra plus Claude Opus 5.6, long context, cross-checked by fresh reviews. |
| [M365 ultra](#m365-ultra) | You want the most compute: several models in parallel, and you've authorized M365. | Parallel waves: GPT-6.3 Astra plus a second family (Fable, or Opus where Fable isn't offered) at `max`, cross-checked by fresh reviews. |
| [M365 max](#m365-max) | You want one model and one call at a time, and you've authorized M365. | Astra at `max` for every role. |
| [Legacy API](#legacy-api) | You need to resume an existing Azure/OpenAI API investigation. | The project's recorded deployment; never an automatic fallback. |

Setup records which mode a machine uses when you don't name one; without
setup, it's native `max`. If M365 can't start the work (an expired sign-in,
a missing CLI, the network, or a throttle), Deep Think runs it natively with
the same profile and tells you why. Work that may already have gone out to
M365 is reconciled first, never run twice.
M365 requires an installed, authenticated
[m365-copilot-api](https://github.com/andyzengmath/m365-copilot-api) and Node.
`ultra` names a parallel profile, not an effort level. Each lane asks for its
model's highest effort: `max` on M365, and natively `ultra` where the host
offers it, else `max`. The earlier M365 names `ensemble-ultra` and
`max-strict` still work.
Each M365 call or wave needs authorization; installing the skill does not
authorize spending or sending sources.

## Models

Native and M365 runs check which models are on offer before every call and
record exactly what they requested. Astra roles take the newest Astra first,
then the highest effort it offers. No role switches model family or requests
a lower effort to fill a gap. To see what a given catalog selects, and why,
try the [model picker](https://andyzengmath.github.io/deep-think/#picker).

| Mode | Astra, in order | Effort | Other models |
| --- | --- | --- | --- |
| Native | GPT-6.3 Astra, then 6.2, then 6 | `ultra`, else `max`; long context when offered | In `ultra`, Claude Opus 5.6, then 5.5, as the second family, by the same effort and context rules |
| M365 | GPT-6.3 Astra, then 6.2, then 6, on the agent runtime or Copilot Chat | `max` | Fable for exploration and counterexamples at `max` where offered; in `ultra`, Fable or Opus (agent runtime, `max`: 5.5 in December 2026) as the second family |
| Legacy API | The project's deployment, `gpt-6-astra` by default | `max` in `pro` mode | After retryable failures: a backup GPT-6 resource, then `gpt-5.6-sol` and `gpt-5.4-pro` |

- **No quiet downgrades.** An older Astra runs only when no newer one is
  offered at the required effort. A refused launch isn't retried on another
  model. To choose a version yourself, pass its exact ID with `--model`.
- **Your host decides what native mode can use.** Deep Think selects from
  the catalog your host advertises now. On 22 December 2026, GitHub Copilot
  CLI advertised GPT-6.3 Astra (1.1M-token long context) and Claude Opus 5.6
  and 5.5, each at `max` with long context. See
  [recognized IDs](CONFIGURATION.md#capability-selection) and
  [host notes](references/native-hosts.md).
- **M365 checks your account live.** GPT-6.3 Astra runs on the agent runtime
  when it's listed there at `max`, and otherwise on Copilot Chat, where `max`
  is a thinking level; the runtime wins when both offer the same version. Fable also takes Chat `max`.
  Deep Think requests Chat `max` only when `models --live` shows that your
  account's model selector offers it, and launch rechecks with
  `--strict-selection`. Chat doesn't report the effort it used, so receipts
  record `max` as requested. An older m365-copilot-api without Chat thinking
  levels keeps Astra roles on the agent runtime and sends Fable Chat no
  effort. An account whose selector doesn't offer Fable gets no Fable role:
  there its Chat tone answered as another model, so `ultra` refuses
  those roles, and `max` runs Astra throughout. A Chat launch also
  refuses while an inherited `M365_*` variable would change its scenario,
  transport or proxy, until you accept it with `--accept-chat-env`.
- **Legacy keeps its history.** The API runner resumes existing
  investigations with their recorded deployment and is never chosen
  automatically. See [legacy configuration](references/legacy-azure-configuration.md).

## Run ultra

Name `ultra`, what it may send, and a call ceiling. For example:

> Use deep-think ultra for the bridge lemma in `proof.md`, with the premises
> in `lemmas.md`. You may send both files and make up to 24 calls for this
> step.

The machine's setup picks the backend unless you name one ("on M365" or
"natively"). The agent then works in waves. A wave is one phase of the step
(frame, draft, screen, repair, audit, or synthesis) run as parallel lanes,
and each lane is its own frozen request with its own receipt. Every delivered
lane is assessed before the next wave opens.
[The wave protocol](references/ultra-waves.md) has the phases and stop rules.

| Step | M365 | Native |
| --- | --- | --- |
| Open | `m365 wave-open --phase draft` | `wave-open --phase draft` |
| Add lanes, once per lane | `m365 prepare --wave <id>` | `prepare --wave <id> --profile ultra` |
| Start | `m365 launch-wave --wave <id> --authorize-m365 --max-calls 24` rechecks every lane and sends them together. | `freeze-wave --wave <id> --max-calls 24` fixes and checks the lanes; your agent starts one worker per lane and `attach`es each. |
| Collect | `m365 collect-wave --wave <id>` reads each lane's own result. | `complete` each lane as its worker finishes. |

Opening a wave and adding lanes make no model call. Every command also takes
`--root` and `--project`; the [M365 guide](references/m365-backend.md#ultra-waves)
and [native waves](SKILL.md#native-ultra-waves) have full examples.

- **Nothing starts past a ceiling.** `--max-calls` covers every call for the
  action on either backend, this wave included. On M365, `--daily-limit`
  (default 150) also counts the calls started from the transcript root in the
  last 24 hours.
- **Know what each lane costs.** Native lanes use your host's own model
  quota. On M365, Astra lanes run on the agent runtime when it lists the
  newest Astra at `max`, as it did in December 2026, and otherwise on Copilot
  Chat; the second family is Fable on Chat where your account offers it, or
  else the newest Opus on the runtime. Every M365 runtime run spends Copilot
  credits: about 41 for a five-line proof.
- **A throttle stops an M365 wave.** Up to four lanes run at once, sharing
  the account's turn budget. If M365 throttles one anyway, or the budget
  holds one back, no further lanes start; running `launch-wave` again later
  sends only the held ones, or `m365 fallback` hands them to native.
- **Reviews cross families.** Two or more reviews of one candidate must come
  from both families. Agreement between lanes is not proof.

## Thinking architectures

Each diagram shows how one research action is scoped, run, and recovered.
Select a diagram for the full-size view. The coordinator decides what to
do next; a delivered answer doesn't start another call or accept a proof.

### Native max

[![Native max: freeze a complete packet locally, run one host-native Astra worker, and read the answer tied to its actual agent ID. Check a complete result or reconcile the original run.](figures/native-architecture.svg)](figures/native-architecture.svg)

The host runs the worker; the Python recorder doesn't call a model.
Independent audits start a fresh worker.
[Native walkthrough](SKILL.md#execute-one-native-turn) · [Detailed flow](figures/native-architecture.md)

### Native ultra

[![Native ultra: prepare one frozen packet per lane, with Astra strategies, an Opus alternative, and an Opus counterexample search. Freeze the wave under a call ceiling with reviews from both families, then start every lane at once as its own host worker and bind each agent ID. Assess every lane, and reconcile an unknown lane rather than start it twice.](figures/native-ultra-architecture.svg)](figures/native-ultra-architecture.svg)

The same waves as M365 ultra, run by your host's own workers: GPT-6.3 Astra
plus Claude Opus 5.6, each at its highest effort with long context.
`freeze-wave` checks and fixes the lanes without a model call; your agent
then starts them all at once and binds each ID. Your host's model quota
applies.
[Native waves](SKILL.md#native-ultra-waves) · [Wave protocol](references/ultra-waves.md) · [Detailed flow](figures/native-ultra-architecture.md)

### M365 ultra

[![Ultra: frame the problem, then run parallel lanes in waves. Independent drafts from two model families, cross-family reviews, repairs, and three fresh audits come before synthesis. Each lane keeps its own frozen packet and receipt, and a throttle stops the wave.](figures/ultra-architecture.svg)](figures/ultra-architecture.svg)

Each wave sends its lanes together under one authorization and a call
ceiling, and every lane is still its own frozen request. Lanes never see
each other's drafts, and agreement between lanes is not proof.
[Wave protocol](references/ultra-waves.md) · [M365 waves](references/m365-backend.md#ultra-waves) · [Detailed flow](figures/ultra-architecture.md)

### M365 max

[![Max: freeze one role and its evidence, use advertised Astra/max, then collect the original result and check review scope coverage.](figures/max-architecture.svg)](figures/max-architecture.svg)

One model, one call at a time. A fresh, version-bound review is independent
of the construction session, not necessarily a different model.
[Review walkthrough](references/m365-backend.md#fresh-version-bound-review) · [Detailed flow](figures/max-architecture.md)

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
| Machine setup, host catalogs, handoffs, and local recorder | [Configuration](CONFIGURATION.md) |
| Ultra waves on either backend | [Wave protocol](references/ultra-waves.md) |
| M365 commands, ultra waves, independent review, recovery, and cleanup | [M365 backend](references/m365-backend.md) |
| What counts as a checked proof | [Research protocol](references/research-protocol.md) |
| Historical API setup | [Legacy configuration](references/legacy-azure-configuration.md) |

## Development

The [figures](figures/) are editable SVGs. The detailed Mermaid flows live
alongside them. The [interactive explorer](docs/index.html) is one HTML
file with no build step (only its typefaces come from Google Fonts); GitHub
Pages serves it from `docs/`.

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
