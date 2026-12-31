# Prompt Relay

[![Tests](https://github.com/Jakobyht/prompt-relay/actions/workflows/test.yml/badge.svg)](https://github.com/Jakobyht/prompt-relay/actions/workflows/test.yml) · [MIT](LICENSE) · macOS · Python 3.11+

Prompt Relay connects **Codex and Claude Code** on one Mac. Give the other assistant one bounded job, get the result back, and keep the original assistant responsible for the final work.

For example, Codex can ask Claude for a Blender shot plan, then build and check the scene locally. In the other direction, Claude can send an authorized cut to Codex for timed picture and sound notes before making the next edit.

## Ask your agent to install it

On a Mac, paste this into a local agent that can run commands and edit your user settings.

> Install Prompt Relay from https://github.com/Jakobyht/prompt-relay on this Mac. Follow the setup instructions in AGENTS.md, preserve my existing settings and verify the installation.

The agent previews the changes, adds the routing instructions and skills, connects the supported tools and checks what still needs sign-in. Open new sessions when it finishes. You complete personal sign-ins yourself. This requires Python 3.11+ and Claude Code. Each additional route requires its native CLI and an eligible subscription. No keys or paid test prompts are needed to install. Cloning the repository alone changes no settings.

Codex and Claude Code use MCP tools. Grok and Gemini can also initiate one text review through the installed command when their clients support shell commands. Run `~/.local/bin/prompt-relay doctor` to inspect the setup without prompting models. The public version accepts public or invented briefs. Keep client work local.

## Collaboration is built into setup

Ask Codex for an educational animation and it can request a timed storyboard from Opus before building the scene. Ask Claude Code to resolve a difficult design choice and it can ask Codex for a test. You can describe the work in your own words. Routine edits and decisive checks stay local.

The [installer](#install-on-macos) adds [Codex instructions](agents/AGENTS.md), [Claude Code instructions](agents/CLAUDE.md) and a [shared skill](agents/prompt-relay/SKILL.md) by default. It registers Codex tools and, when a recipient CLI is available, the reverse tools in the default Claude Code account. Downloading the repository or previewing the install leaves host settings untouched. Sign-ins and host approval prompts still apply.

You can also [connect Gemini and Grok](docs/setup.md#gemini-and-grok-subscription-clients) as text reviewers in either host. Prompt Relay uses the installed Google Antigravity and Grok CLIs with their own sign-ins. Run `prompt-relay providers` to check availability without sending a question.

## A short round trip

Codex calls `review_claude`. Claude Code calls `ask_codex`. Send just a prompt for an isolated, temporary question.

```json
{"prompt":"Invent one counterexample to the claim that a timed-out job is safe to repeat."}
```

The host selects one useful question, receives the answer in the same tool call, verifies it and continues. Both routes request low effort and at most 100 words. There is no separate inbox, polling step or chain of agents. Larger drafts and media reviews use medium effort by default. Keep private work local. [Check both hosts](docs/setup.md#connect-claude-code-to-codex) and choose approvals for your account.

## Pick a conversation

When a follow-up will depend on earlier work, create a named chat with the first question. This works in either direction.

```json
{"new_chat":"register","context":"Four-bit rising-edge register","prompt":"Suggest a test that distinguishes it from a transparent latch."}
```

Later, send a second question to that exact chat.

```json
{"chat":"register","prompt":"What should the output be on the second sample of your test?"}
```

The receiving CLI resumes its native session. The caller gets the answer, chat name and turn number. `list_chats` shows only saved relay names, purposes, turn counts and availability on that side. The two directions have separate histories. [Open or link an existing session](docs/routing.md#saved-conversations) from the local CLI. Keep every turn public or invented.

## Try a decision offline

These commands read no prompts, send nothing and require no account or API key. Run them in a checkout with Python 3.11 or newer.

```sh
python3 -IS -B relay.py plan blender --public
python3 -IS -B relay.py plan automation --public --decisive-test
python3 -IS -B relay.py plan preview --from claude --approved
```

The first command returns a plan like this.

```json
{
  "action": "create_with_claude",
  "arguments": {"kind": "data", "skill": "cinematic-blender", "model": "opus"},
  "reason": "Ask for a shot plan or dimensions. Model, render and inspect locally.",
  "sent": false
}
```

The second keeps the test local. The third recommends a review of the approved cut. The planner uses the facts you supply. It cannot grant consent, classify arbitrary confidential text or guarantee that a model will delegate.

## Choosing the right route

| Situation | Route | What the original agent checks |
| --- | --- | --- |
| Small edit, private context, current research, or a decisive local test | Stay local | The original sources, files or tests |
| Large, self-contained task using public or invented material | `create_with_claude` | Draft, standalone code, analysis or JSON against acceptance criteria |
| Educational animation or explainer script | `create_with_claude` with Opus and `kind=data` for timed beats or `kind=writing` for prose | Check teaching sequence, timing and claims locally |
| 3D prop, garment, lighting or animation | `create_with_claude` with `kind=data` and `skill=cinematic-blender` | Build and inspect the Blender shot locally |
| Short 2D motion graphic | `create_with_claude` with `kind=video` | Storyboard, rendered MP4, subtitles and audio |
| Codex needs a short independent answer | `review_claude` | Check the answer or reproduce the counterexample |
| Explicit request to ask Claude | `ask_claude` | Check its answer independently |
| Claude needs a short independent answer | `ask_codex` | Verify the proposed counterexample or test |
| Two supplied accounts disagree | `ask_gemini` from either host | Each discrepancy against both texts |
| A decision rests on one untested explanation | `ask_grok` from either host | A prediction that would distinguish alternatives |
| Claude has an authorized video preview | `review-video --send` | Compare timed evidence to that exact cut, revise and recheck |

See [worked examples](docs/routing.md) and the short instructions for [Codex](agents/AGENTS.md) and [Claude Code](agents/CLAUDE.md).

## Install on macOS

Use your own trusted native [Claude Code CLI](https://code.claude.com/docs/en/cli-reference) and a compatible personal subscription. The optional reverse routes require the [Codex CLI](https://developers.openai.com/codex/cli/) signed in with ChatGPT. Install only where your account and organization rules permit these uses. Model calls consume quota and can incur costs. Verify billing and disable extra usage before connecting.

1. Clone the repository and inspect `install.py`. Use a user-controlled Python 3.11+ interpreter. For video, install FFmpeg with FFprobe and a Python environment containing Pillow. The 2D renderer uses macOS fonts and optionally the system voice.
2. Fresh installs request `claude-opus-5-6` by default. Choose the exact Opus model ID your Claude CLI and account support. The relay checks the responding ID. An alias that resolves to a different ID will fail verification. The installer checks required flags and pins the local executable. It never downloads another CLI.
3. Preview the changes, check the paths, then apply them. Use `--codex /absolute/path` if Codex is outside PATH. To manage host settings yourself, use `--no-agents` to skip instructions and skills, `--no-register` to skip both tool registrations, or `--no-reverse` to skip just the Claude Code registration. Use the same options for preview and apply. These switches leave existing settings in place.

```sh
git clone https://github.com/Jakobyht/prompt-relay.git
cd prompt-relay
printf 'Exact Opus model ID for your account  '
read -r OPUS_ID
python3 -IS -B install.py --opus-model "$OPUS_ID"
python3 -IS -B install.py --opus-model "$OPUS_ID" --apply
```

4. Connect one profile interactively. Sign in through the vendor’s browser flow. Keep login codes and credentials out of chats. Then open a fresh Codex or Claude Code session.

```sh
~/.local/bin/prompt-relay setup a
~/.local/bin/prompt-relay status
~/.local/bin/prompt-relay plan --help
```

The status command checks configured logins without prompting a model. One profile is sufficient. The optional `b` and `c` slots are for other eligible personal subscriptions you control. The desktop app can keep its own sign-in. [Setup, limits and removal](docs/setup.md) covers individual flags, approval prompts and upgrades.

5. Sign in to Codex with ChatGPT for reverse checks. Open fresh sessions. Follow [Check both directions](docs/setup.md#connect-claude-code-to-codex) for verification, missing tools and non-default Claude profiles.

Try a planning-only request in each host. “Describe how you would storyboard a 30-second lesson on wheel motion. Which available skill and tool would you use? Do not send anything.” Codex should identify the Opus data route. Claude Code should lead the storyboard itself. Repeat with a spelling fix, which should stay local. Model decisions can vary. The offline planner only tests the intended rules.

## What leaves the Mac

A Claude text request sends the approved brief and fixed task guidance to Anthropic. A restricted worker gets no built-in tools, project attachments or additional MCP servers. The Blender option adds selected sections of [reviewed notes](relay.md). Model-generated code is saved as text. Inspect it before using it.

Named sessions persist in the provider CLI's local history. On resume that CLI can include prior turns in the model request. The relay never copies the sender's full conversation to the other assistant. Only link an idle session if its entire history is suitable for the other assistant to learn from.

An authorized Codex text check sends its brief to OpenAI. An authorized video review sends the question, sampled frames and audio from the selected interval. Use `review-video --prepare` for a local preview. The editor keeps ownership of the source. Never upload private recordings, account state or logs as examples.

A Gemini or Grok text question goes to the selected native client. Its service receives the brief and CLI context. The client can save history and use quota. Run `doctor` to check registration and account status without sending a question.

The router checks identity and reported usage limits, and stops on uncertain delivery. Reports can be stale or missing. No automatic retry follows a failed send. See [the data boundary and limitations](SECURITY.md).

## Development

Run the offline suites from the checkout. The media suite requires FFmpeg and FFprobe. The fixtures use synthetic profiles, a fake CLI and generated colour frames and tones.

```sh
python3 -IS -B test_relay.py
python3 -IS -B test_integration.py
python3 -IS -B test_subscriptions.py
python3 -IS -B test_video_review.py
```

The [six-second example](examples/beat.json) can be rendered with `~/.local/bin/prompt-relay render examples/beat.json` on a configured Mac. See [contributing](CONTRIBUTING.md) for what each test proves.

## License

[MIT](LICENSE). The repository contains the relay source and its tests. Claude Code, Codex, Blender, FFmpeg and their services remain separate dependencies.
