# Ultra waves

`ultra` can run one research action as a series of **waves**. A wave is one
phase of the action, run as parallel lanes. Each lane is an ordinary frozen
request with its own packet and receipt; only the start is shared. Waves
always run `ultra`; `max` runs one request at a time.

The protocol is the same on both backends. Only the lanes' models and how they
start differ:

| | M365 | Native |
| --- | --- | --- |
| Astra lanes | The newest Astra at `max`, on the agent runtime or Copilot Chat | Your host's newest Astra at its highest effort, long context when offered |
| Second family | Fable on Chat where offered, else the newest Opus the agent runtime lists (`--model opus-5.5` in December 2026) | Claude Opus 5.6, else 5.5 (`claude-opus-5.6` in Copilot CLI), at its highest effort |
| Start | `m365 launch-wave` checks every lane and sends them together | `freeze-wave` checks and fixes the lanes; your agent then starts one worker per lane and attaches each ID |
| Commands | [M365 guide](m365-backend.md#ultra-waves) | [Native ultra waves](../SKILL.md#native-ultra-waves) |

## Phases

| Phase | Lanes | Purpose |
| --- | --- | --- |
| `frame` | 1 Astra | Restate the exact problem, quantifiers, and success test. Misreading the problem is a leading failure. |
| `draft` | 3–4 | Independent attempts on the same packet: Astra with different strategies, a second-family attempt, and a counterexample lane. |
| `screen` | 2 per candidate | Fresh reviews from two model families. |
| `repair` | 1–2 | The best candidates, against named obligations. |
| `audit` | 3 | Fresh final audits across both families. |
| `synthesis` | 1 Astra | Exposition and citations for the surviving candidate. |

## Rules

- **A call ceiling.** Starting a wave needs `--max-calls`: the most model
  calls this action may use, counting earlier calls on either backend and
  this wave's lanes.
- **Lanes are fixed once the wave starts.** To change a wave, open a new one.
  If M365 can't send a wave, `m365 fallback --wave` closes the lanes it never
  sent so they can run natively; a lane that may have gone out is reconciled
  first.
- **Two families review each candidate.** Two or more reviews of one
  candidate must come from both model families. A review lane names the
  frozen candidate (`--candidate-file`) and runs with independent context.
- **Draft lanes never see each other's results.** Votes and agreement
  between lanes don't establish a proof; reviews do. Replace a stateful
  repair critic with a fresh one every three rounds.
- **Assess before the next wave.** One wave runs at a time per project, and
  every lane's result is assessed before the next wave opens.

## When to stop

- three fresh audits pass with every scope covered (M365 checks each
  review's scope coverage; natively, the coordinator does);
- a counterexample is confirmed by computation or two independent reviews;
- the call ceiling is reached, which leaves the action unresolved;
- one obligation needs a second repair, which calls for a replan.

A clean wave yields an audited candidate. Accepting the theorem remains the
coordinator's and the proof graph's decision.
