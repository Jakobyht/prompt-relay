# Give the other assistant one useful job

The host decides whether to delegate. New sessions load short host instructions installed by default. The `prompt-relay` skill expands the decision rules when a task matches. Start with one contribution that can change the outcome. Codex also receives tool descriptions from the MCP server. The worker sees only the approved material and task guidance. One assistant owns the final answer and edits.

## First check whether the handoff will help

1. Can a test, calculation, source or small edit settle it? Do that locally.
2. Can you isolate useful public or invented material without copying files, internal details, user feedback or private data? Otherwise keep the work local.
3. Is a standalone deliverable easier to check than to produce, or could an unresolved decision change the result? Choose the route below. A request to stay local always wins.
4. State the expected format, constraints and acceptance test. Check the result. If delivery is uncertain, do not resend. Finish locally where possible.

Use `prompt-relay plan --help` for the full list of cases. `--public` describes the brief. `--approved` records your judgment for this decision only. Neither flag sends anything.

## One question in either direction

Use `review_claude` from Codex or `ask_codex` from Claude Code with just `{"prompt":"Invent a minimal test for a counter that increments twice on a single rising edge."}`. Both accept up to 1,600 characters for a short request. The tool returns `claude_text` or `codex_text` in the same call. Read `truncated` before relying on completeness. Both ask for at most 100 words and cap the returned answer at 1,800 characters.

For example, the caller can hold the clock high for two samples after a single rising edge. The expected count stays at one. Use the other assistant's idea to run that test yourself. No second call is needed. Skip this handoff when you already know the decisive test.

## Comparing evidence and testing assumptions

In either host, `ask_gemini` can compare two short public accounts of the same event. Ask which dates conflict and require a phrase from each account. For an alternative hypothesis, `ask_grok` can suggest one other explanation for a fictional drop in sales and a prediction that distinguishes it. Check the text or run the test locally. These are workflow suggestions. They do not establish which model is best.

Use only `{"prompt":"…"}` with up to 4,000 characters. In Claude Code prefix these names with `mcp__prompt_relay__`. Choose one tool and stop if unavailable. Neither subscription route accepts a saved conversation, files or media.

## Saved conversations

Choose the receiving assistant first. Use `review_claude` or `create_with_claude` for Claude Code and `ask_codex` for Codex. The same optional arguments work on all three.

| What the next turn needs | What to send |
| --- | --- |
| An independent check | Just `prompt` and any required task arguments. This is the default. |
| A new line of work that will have follow-ups | Add `new_chat` and a short public `context` describing its purpose. The initial question starts the session. |
| The reasoning or code from a particular earlier exchange | Add `chat` with the exact existing name. The receiving CLI restores its own context. |
| A choice between earlier conversations | Call `list_chats` with no arguments. Match the public purpose and a `ready` state. Stay local if ambiguous. |

Use a lowercase letter followed by up to 47 lowercase letters, digits or hyphens. The context is optional and has a 160 character limit. A new name must be unused on that side. A name in one direction does not share context with the same name in the other direction. No need to choose an account or model. Named Claude requests use the configured Opus model and stay on the original verified account. Codex uses the configured Codex CLI model. Reviews stay short even in saved sessions.

For example, Claude Code could send `{"new_chat":"retry","context":"Synthetic queue worker","prompt":"Consider this pseudocode. send(job) then mark_done(job). Which failure matters?"}` to `ask_codex`. Later, `{"chat":"retry","prompt":"How does the answer change if the recipient deduplicates by job ID?"}` goes back to the same Codex thread. The answer includes `chat` and `turn`, the count of completed relay exchanges. A separate code review can start its own name.

### Local controls

These are equivalent manual operations. New and follow-up turns use the subscription and require automatic mode. A delegated worker cannot start another delegation. Run Codex-bound examples from a normal terminal outside a Codex session.

```sh
printf '%s\n' 'Give one test for a rising-edge register.' |
  prompt-relay chat new codex register --context 'Four-bit register'
printf '%s\n' 'Give the expected output for that test.' |
  prompt-relay chat send codex register
prompt-relay chat list codex
prompt-relay chat open codex register
```

Replace `codex` with `claude` to target Claude Code. The send operations create or resume native CLI sessions without moving your desktop focus. `open` is a separate local action. It requests the Codex thread through the Mac's `codex://` handler or resumes the original Claude Code profile interactively in a terminal. The relay never opens a browser chat or requires Claude Desktop.

### Bringing in an existing chat

Only link a finished, idle native session whose **entire history** you are comfortable disclosing to the calling assistant. Linking enrolls the session for future automatic calls from that host. Anyone with access to that host could request earlier details. Do not link private or active work. Verify the exact session UUID locally and substitute it for `SESSION_UUID` below. These commands require a local terminal and are absent from MCP.

```sh
prompt-relay chat link codex queue SESSION_UUID --public --context 'Invented queue example'
prompt-relay chat link claude lamps SESSION_UUID --public --profile a --context 'Fictional lamp study'
```

The Codex session must have a current, unarchived entry in the local CLI index. Claude sessions must exist under the selected relay profile. There is no global title search or most-recent fallback. A missing, archived, edited or ambiguous target stops the call. After outside edits, review the entire chat and run `prompt-relay chat refresh codex queue --public` to approve its new contents. A pending turn cannot be refreshed. Check the original session for the outcome before doing anything else. `prompt-relay chat forget codex queue` removes the routing entry and leaves the native conversation intact. Avoid reusing a retired name for a different topic.

## Codex asks Claude

The following are example MCP arguments. The real model tools consume subscription capacity. Ask for the smallest independent unit that would change the result.

### Educational storyboard

For a substantial new explainer, consider a timed sequence before rendering. For example, a request to explain the seasons with a 3D globe can use one `create_with_claude` call.

```json
{"model":"opus","kind":"data","skill":"cinematic-blender","prompt":"Plan a 40-second Blender lesson for teenagers. Return narration, shot timings, camera and globe positions. Address one misconception about the seasons and give a visual test."}
```

Check whether the globe keeps the same axial orientation over its orbit. Compare the hemispheres on both solstices and time the spoken words. A script alone uses `kind=writing`. A trim, caption fix or local-only request stays in the original host. When Claude Code leads the same lesson, keep the creative work there and involve Codex only for a useful independent test or authorized review.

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
