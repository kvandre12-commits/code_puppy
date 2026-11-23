# Just-in-time Android capability discovery

## Status

Experimental, default off. This is the smallest vertical implementation of the
frozen Project OS capability-discovery architecture. It does not install a
framework, replace the agent loop, or mutate the live runtime.

## What was already present

The implementation reuses existing production seams rather than inventing a
second capability system:

- `android_capability_graph_kit` exports `android.capability_graph.v1`;
- `droidpuppy_doctor` supplies live surfaces, routes, blockers, and verification;
- provider plugins register real native tools in Code Puppy's tool registry;
- `filter_agent_tools` can remove tools from one agent without unregistering them;
- Pydantic AI's public `Agent.toolset(per_run_step=True)` API reevaluates the
  resolved toolset between model steps.

The missing bridge was discovery state -> graph resolution -> JIT tool binding.

## Control and execution planes

When enabled for `code-puppy`, the static Android/DroidPuppy tool soup is removed
from that agent's model-visible surface and replaced by one control tool:

```text
discover_android_capability
```

The first experiment supports three capability classes:

```text
android.browser.open_url
android.browser.dom.read
android.browser.dom.act
```

A successful discovery stores only the graph-routed, registered tools for that
capability. On the next model step, the dynamic toolset exposes those real tool
schemas. Discovery does not funnel execution through a generic megatool.

Blocked, unknown, unadvertised, or unregistered capabilities return:

```text
UNAVAILABLE
```

and bind nothing. Passing `release` removes the current selection. Run-start and
run-end callbacks also clear selection so temporary capability exposure does not
become ambient authority.

## Enable the experiment

Default target agent:

```bash
export DROIDPUPPY_JIT_CAPABILITIES=1
code-puppy
```

Choose explicit agents with a comma-separated allowlist:

```bash
export DROIDPUPPY_JIT_CAPABILITIES=1
export DROIDPUPPY_JIT_AGENTS=code-puppy,field-agent
```

With the feature absent or false, the plugin changes no tool surface and adds no
dynamic toolset.

## Example flow

```text
model-visible Android surface:
  discover_android_capability

call:
  discover_android_capability("android.browser.dom.read")

if CDP provider is ready:
  status: RESOLVED
  binding: next_model_step
  tools: [android_browser_read_page, ...]

next model step:
  only those routed native browser-read schemas are added

end of run:
  selection released
```

No Playwright semantic operation is aliased to an Android coordinate action.
Provider semantics are preserved by a fixed capability-to-tool allowlist plus
intersection with both the live graph route and registered host tools.

## Verified behavior

A scripted same-run model test proves the model-visible surface changes between
steps without rebuilding the agent:

```text
step 1  discovery only
step 2  discovery + selected real tool
step 3  selected tool remains usable
release discovery call
step 4  discovery only
```

The first implementation replaced a ContextVar value inside the discovery tool.
That failed because Pydantic AI executes tools in copied contexts. The corrected
implementation installs one mutable selection cell per run before task creation.
Child tool tasks and dynamic-toolset evaluation share that cell by reference,
while concurrent-run tests prove separate runs do not leak selections.

A read-only live graph probe on the Android target reported native URL handoff as
ready and both CDP-backed DOM classes as blocked while no ADB device was
connected. The resolver therefore exposes handoff and honestly refuses deeper
DOM semantics in the current state.

## Model-boundary measurement

Run the offline benchmark with the existing environment:

```bash
python scripts/measure_jit_capability_surface.py \
  --output evidence/benchmarks/jit-capability-model-boundary-20261123.json
```

It loads repository built-in plugins under an isolated empty configuration,
captures the `function_tools` records handed to a scripted model, sorts and
serializes those records as canonical JSON, and counts them with the installed
`tiktoken` `o200k_base` encoding.

| State | Tools | Droid tools | Schema bytes | Tokenizer-counted schema tokens |
|---|---:|---:|---:|---:|
| Full ambient | 223 | 146 | 111,637 | 25,614 |
| JIT permanent | 78 | 1 | 51,399 | 11,630 |
| URL handoff resolved | 80 | 3 | 52,525 | 11,889 |
| Released | 78 | 1 | 51,399 | 11,630 |

Relative to the full ambient surface, the permanent JIT surface removes 145
tools (65.02%), 60,238 canonical schema bytes (53.96%), and 13,984
`o200k_base` tokens (54.60%). Resolving URL handoff adds only the two routed
native tools. Releasing the capability restores the exact permanent-surface
schema hash and token count.

This is an exact tokenizer count for the canonical model-boundary tool records.
It is **not** provider billing, total request tokens, cache behavior, latency, or
a claim that every provider serializes tool definitions identically.

Published receipt SHA-256:

```text
b5cb4d2ad6b3c8200ca36398cb6a4a1db22a58c7f30e01925c410aa0cd1ff9ac
```

## Deliberate limits

This is a vertical slice, not the whole capability empire:

- Android browser capabilities only;
- environment-variable opt-in rather than a settings UI;
- no cross-process catalog;
- no capability-ranking competition between multiple ready providers yet;
- no claim of reduced provider tokens until a transport-level benchmark runs.

The next evidence step is transport-level schema/token measurement on the real
model path, followed by adding another provider family only if the measurement
supports it.
