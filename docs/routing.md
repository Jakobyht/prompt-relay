# Give the other assistant one useful job

The host decides whether to delegate. A new chat can read the short operating instructions installed with `--agents`. Codex also receives tool descriptions from the MCP server. The worker sees only the approved material and task guidance. One assistant owns the final answer and edits.

## First check whether the handoff will help

1. Can a test, calculation, source or small edit settle it? Do that locally.
2. Can you isolate useful public or invented material without copying files, internal details, user feedback or private data? Otherwise keep the work local.
3. Is a standalone deliverable easier to check than to produce, or could an unresolved decision change the result? Choose the route below. A request to stay local always wins.
4. State the expected format, constraints and acceptance test. Check the result. If delivery is uncertain, do not resend. Finish locally where possible.

Use `prompt-relay plan --help` for the full list of cases. `--public` describes the brief. `--approved` records your judgment for this decision only. Neither flag sends anything.

## One question in either direction

Use `review_claude` from Codex or `ask_codex` from Claude Code with just `{"prompt":"Invent a minimal test for a counter that increments twice on a single rising edge."}`. Both accept up to 1,600 characters for a short request. The tool returns `claude_text` or `codex_text` in the same call. Read `truncated` before relying on completeness. Both ask for at most 100 words and cap the returned answer at 1,800 characters.

For example, the caller can hold the clock high for two samples after a single rising edge. The expected count stays at one. Use the other assistant's idea to run that test yourself. No second call is needed. Skip this handoff when you already know the decisive test.

## Codex asks Claude

The following are example MCP arguments. The real model tools consume subscription capacity. Ask for the smallest independent unit that would change the result.

### 3D production

```json
{
  "kind": "data",
  "skill": "cinematic-blender",
  "prompt": "Plan a 45 mm rear shot of an invented courier adjusting a brass lamp. Return JSON with camera, dimensions, seam pairs, reflection placement and two numerical checks. Keep every face outside the direct and reflected views."
}
```

Use `create_with_claude`. Check the `skill_sections` receipt, inspect the JSON and construct the shot locally. Do not execute returned code. The optional [technical notes](../relay.md) cover camera, props, tailoring, lighting and verification. The worker cannot invoke a slash command or open Blender. `skill=auto` selects sections for matching briefs. Use `skill=none` to opt out. The full interactive filmmaking environment is separate.

### Large coding task

Keep the repository in the original session. Give `create_with_claude` a standalone, invented interface with `kind=code` or ask for test cases using `kind=data`. For example, describe a two-state queue and ask for event sequences that expose duplicate deliveries. Write and run independent local tests, then implement the change yourself.

### Unresolved design question

Use `review_claude` once with `focus=design` or `focus=logic`. For example, “A queue commits an order, crashes before marking it complete and later receives the same event. Under what assumption is deduplication by event ID sufficient? Give one counterexample.” Reproduce the counterexample locally. If a local test already settles this, skip the review.

### 2D motion graphic

Use `create_with_claude` with `kind=video` for 6 to 180 seconds of motion graphics. Formats are `landscape`, `portrait` and `square`. Audio choices are `music`, `tones`, `voice` and `silent`. Claude returns structured scene data. The local renderer validates the storyboard, encodes H.264 and checks the output. The editor checks visual and audible quality. Revise the saved storyboard locally with `prompt-relay render PATH`.

## Claude Code asks Codex

For short questions, use the [registered tool](setup.md#connect-claude-code-to-codex) above. The relay checks login and flags during the same call. Do not separately preflight each question. If the tool is off or fails, continue locally.

For manual diagnostics, these commands use the local executable, normally `~/.local/bin/prompt-relay`. They check readiness without prompting a model.

```sh
prompt-relay ask-codex --check
prompt-relay review-video --check
```

For a separate explicit request, send a standalone text question on stdin. The answer comes back to the same terminal.

```sh
printf '%s\n' 'Invent a failing test for a queue that marks completion only after a restart.' |
  prompt-relay ask-codex --send-public
```

For an approved preview, choose the exact interval. The local preparation command saves media locally. The send command contacts OpenAI. Each output folder must be new.

```sh
prompt-relay review-video --prepare preview.mp4 --start 2 --end 6 --fps 4 --out samples
printf '%s\n' 'Does the click agree with hand contact and the first visible lamp reflection? Give timed evidence, the edit and how to verify it.' |
  prompt-relay review-video --send preview.mp4 --start 2 --end 6 --fps 4 --out review-v1
```

Review uses 1, 2, 4 or 8 frames per second with at most 180 pictures and 180 seconds per request. Sound is sampled separately. The review requires evidence from all media windows and sound confirmation if audio exists. Sampling can miss an event between frames. Compare `feedback.json` with the actual cut. An incomplete receipt signals uncertainty. Keep the edit with Claude, fix the source, then verify the affected moments.
