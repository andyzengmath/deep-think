# Deep Think

Persistent mathematical research through your coding host's native agents,
with complete source packets, visible history, and durable local receipts.

- Prefer advertised **GPT-6.2 Astra**, then **GPT-6 Astra**.
- Prefer advertised **ultra**, then **max** reasoning, with long context when
  supported. Never guess model IDs or silently lower the requested effort.
- Use the native agent capability in Microsoft Copilot in Code or GitHub
  Copilot, without an Azure endpoint, API key, or separate SDK.
- Use the same portable records from Codex, Claude Code, and compatible
  Agent Skills hosts. Astra availability is host-dependent; missing access
  is reported rather than silently replaced by another model/provider.
- Preserve full sources, native job IDs, failed attempts, and separate
  requested versus observed settings. A delivered answer is not proof acceptance.

The Python recorder prepares and reconciles work. **It never calls a model.**
The coordinating agent must invoke one native worker and record its actual
result. This is not a standalone inference client.

## Install

Install the complete repository into your host's supported skill directory.
Native recording uses only Python 3.10+ and its standard library; API
dependencies are not required.

For a user-level Copilot installation in Windows PowerShell:

```powershell
git clone https://github.com/andyzengmath/deep-think.git "$HOME\.copilot\skills\deep-think"
```

For Codex, use its supported `.agents\skills\deep-think` directory. For
Claude Code, use `.claude\skills\deep-think`. Project-local Copilot installs
can use `.github\skills\deep-think`. Inspect the installed host's discovery
help; do not overwrite an existing installation without reviewing it.

See [host compatibility](references/native-hosts.md) for native delegation,
cross-host handoffs, and the distinction between portability and model access.
Use `python3` instead of `python` on hosts where that is the interpreter name.

## Use

Ask your agent:

> Use deep-think for this bounded mathematical question. Discover the native
> Astra model and its highest supported effort, preserve all required sources,
> and distinguish the delivered candidate from an independently checked proof.

The agent follows [SKILL.md](SKILL.md), observes the host's actual catalog,
freezes a complete packet, invokes a native worker, then archives the result.
To inspect the local recorder:

```powershell
python "<skill-dir>\scripts\deep_think.py" --help
python "<skill-dir>\scripts\deep_think.py" select --catalog "host-catalog.json"
python "<skill-dir>\scripts\deep_think.py" status `
  --root "C:\research\deep-think-transcripts" --project "project-slug"
```

See [CONFIGURATION.md](CONFIGURATION.md) for the catalog format and
`prepare`, `attach`, `complete`, and `record-failure` commands.
Preparation makes zero model requests. Status is local inspection, not proof
that a native worker is still running or has been cancelled.

## Continuing and reviewing research

Keep the original absolute transcript root and stable project slug.
Native records live in `deep-think-transcripts\<project>\native\requests`.
Normal continuation preserves visible input and answer history; it does not
replay hidden reasoning. Independent audits use fresh workers and frozen
candidate/source bodies, without priming from favorable earlier verdicts.
Context checkpoints are explicit and preserve their original records.

For sustained investigations, install the separate
[proof-search](https://github.com/andyzengmath/proof-search) skill. It owns
root-directed action selection, proof promotion, and the versioned graph.
After each completed research update or proof-verification stage, commit
the publishable changes, push, verify the remote commit, then continue.
Publication failure pauses new research; a push is not mathematical evidence.

## Migrating existing projects

Do not delete or rewrite old API contexts, transcripts, locks, or journals.
Reconcile existing work before starting another invocation. A first native
packet alongside legacy state requires an explicit migration note and
complete visible source inputs; opaque API context is not silently imported.

The existing Azure/OpenAI implementation, sign-in methods, and crash
recovery remain available only through explicit legacy commands:

```powershell
python "<skill-dir>\scripts\deep_think.py" azure --help
python "<skill-dir>\scripts\deep_think.py" azure status `
  --root "C:\research\deep-think-transcripts" --project "project-slug"
```

The `azure` prefix selects the preserved legacy API runner, including its
previous OpenAI option. Bare `ask`/`resume` commands now fail rather than
silently invoking an API. Python callers of the legacy functions are unchanged.
Read [the legacy workflow](references/legacy-azure.md) and
[legacy configuration](references/legacy-azure-configuration.md) before use.
Native failures never enable API failover.

## Privacy and validation

Native mode does not load a credential env file or change accounts/settings.
Packets contain the supplied sources and research history; review every
file before publishing. The recorder is not a permission sandbox or a proof
oracle. Unknown model/effort/usage observations stay null, and worker
context-completeness attestations are not provider telemetry.

```powershell
python -B -m unittest discover -s tests -p "test_native_research.py"
```

The legacy regression suite additionally needs `scripts\requirements.txt`.
When those dependencies are installed:

```powershell
python -B -m unittest discover -s tests -p "test_*.py"
ruff check .
ruff format --check .
```
