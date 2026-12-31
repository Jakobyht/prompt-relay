# Setup and maintenance

The [quick start](../README.md#install-on-macos) installs a single-user macOS CLI. The router expects Python 3.11 or newer. No daemon, package registry login or server deployment is required.

## Agent-led setup

See [the setup playbook](../AGENTS.md). `install.py` defaults to a preview. It selects `claude-opus-5-6` on a fresh install and preserves the existing Opus pin when omitted on an update. Pass `--opus-model` for a different supported exact ID. Model access requires a separate check.

A configured [Grok CLI](https://docs.grok.com/build/features/project-rules) gets a separate `~/.grok/rules/prompt-relay.md` and `~/.grok/skills/prompt-relay/SKILL.md`. A configured [Antigravity CLI](https://antigravity.google/docs/learn/prompting/) gets those two files under `~/.gemini/config`. Existing rule files stay in place. These host integrations use the shell and respect normal command approval. They do not register an additional MCP server. `--no-agents` skips all host guidance. Remove only those two relay files per host when uninstalling. A delegated worker must never initiate another request.

Run `~/.local/bin/prompt-relay doctor` after setup. It reports the standard user configuration, model-free account checks and the tools configured for each MCP host. Project policies, custom homes, trusted workspace settings and host permission prompts can further restrict availability. Confirm discovery in a fresh session. `~/.local/bin/prompt-relay plan code --from grok --public` is an offline route preview. `consult --from grok codex` would **send** one short public question from stdin. Select a different configured recipient with the last argument. Gemini uses `--from gemini`. An opt-out, missing target or self-call stops delivery.

## Executables and model IDs

- Use a trusted native Claude Code installation. The installer examines the executable you provide, probes its supported flags and records its SHA-256 digest locally. Pinning detects subsequent changes and cannot establish the provenance of an arbitrary executable. The last macOS smoke test used Claude Code 2.1.345. Check support on your own build.
- Pass `--claude /absolute/path` if the right executable is not on PATH. Use a full model ID supported by your account for `--opus-model`. The response is checked against that exact ID. Short questions request `low`, larger drafts and media reviews request `medium`. A null reported effort means the CLI did not confirm the requested setting. Choose a higher Claude effort explicitly only when needed.
- `--fable-model` is optional. When configured, exceptional proof and algorithm reviews can select it on a compatible Max or Ultra profile. Without that option the primary model handles those checks. Confirm your plan and billing settings before enabling a model. This project cannot guarantee that account settings stay unchanged.
- For reverse handoffs, `--codex` selects the trusted Codex executable and `--codex-model` selects an optional model ID. By default the CLI selects its model. The Codex commands require a compatible CLI with ephemeral, read-only runs and the specified feature controls. Check both directions separately.
- Optional rendering uses Pillow in the installer’s Python environment, FFmpeg and FFprobe in common Homebrew or system locations, Avenir Next and Menlo. Voice mode also uses the macOS Samantha voice. For example, create a dedicated virtual environment and use its Python to install the relay.

```sh
python3 -m venv "$HOME/.local/share/relay-venv"
"$HOME/.local/share/relay-venv/bin/python" -m pip install Pillow
"$HOME/.local/share/relay-venv/bin/python" -IS -B install.py --help
```

## What installation changes

| Location | Purpose |
| --- | --- |
| `~/.local/bin/prompt-relay` | Launcher using the selected Python |
| `~/.local/share/prompt-relay` | Python modules and private `runtime.json` containing executable paths, digest and model IDs |
| `~/.config/prompt-relay` | Profile slots, login state, private routing state, lock and an empty working directory |
| `~/.codex/config.toml` | Default allowlist for five core tools and two optional subscription tools. A fresh registration asks for approval on model calls |
| `~/.config/prompt-relay/chats.json` | Local aliases, purposes, native session IDs, profile bindings, file metadata and delivery state. Created on the first saved handoff |
| `~/.codex/AGENTS.md` and Claude `CLAUDE.md` files | Managed instructions in both hosts and the three relay profiles. A nonempty global Codex AGENTS.override.md takes precedence |
| `~/.agents/skills/prompt-relay/SKILL.md` | Shared routing skill for Codex |
| `~/.claude/skills/prompt-relay/SKILL.md` | Claude Code routing skill, also installed under each relay profile |
| `~/.claude.json` | When a recipient is configured, the Claude CLI adds the user-scoped reverse MCP registration |
| `~/Downloads/Claude Projects` | Generated drafts, storyboards and video outputs |

**Default installation changed in 3.5.** Review the preview before applying or updating. Instructions and registration are enabled by default. The older `--agents` and `--register` flags still work. Pass `--no-agents` to leave host instructions and the routing skill alone. Pass `--no-register` to leave both MCP registrations alone, or `--no-reverse` for the Claude Code side only. These options do not remove previously installed files. The existing pinned Blender notes remain part of the relay.

The installer updates the marked instruction block and preserves surrounding text. Keep local account and model requirements outside the markers. Changed skill files require review before using `--update`. The installer targets the standard Codex and Claude home directories. For customized homes manage registration and guidance yourself. The skill describes when to use a tool. Host permissions, account eligibility and user instructions still apply.

Check `prompt-relay plan storyboard --public` and `prompt-relay plan storyboard --public --local-only`. Expect Opus data and local respectively. Neither contacts a provider.

The installer refuses a different or disabled MCP registration. Existing approval preferences remain unchanged. The optional `--idle-helper` compiles [the macOS idle helper](../relay-idle.c) with the system C compiler. Without it, the Python worker stays resident while connected.

## Connect Claude Code to Codex

The installer uses `claude mcp add` for the default Claude Code user when a Codex executable or another subscription client is found. It skips a matching registration and stops on a conflicting one. It leaves the host’s tool approvals intact. If registration fails or times out, the installer rolls back its managed files. The Claude CLI owns its user settings, so check the registration before trying again.

After installation, sign in to Codex with ChatGPT. Check both tools in a trusted working directory.

```sh
codex mcp get prompt_relay
"$HOME/.local/bin/prompt-relay" ask-codex --check
claude mcp get prompt_relay
```

If Codex was unavailable, rerun setup with `--codex /absolute/path --update` and review the preview before applying. For a missing reverse registration or a separate interactive Claude profile, run the following only after verifying that profile has no conflicting registration.

```sh
"$HOME/.local/bin/prompt-relay" ask-codex --check
claude mcp add --scope user --transport stdio prompt_relay -- "$HOME/.local/bin/prompt-relay" serve-codex
claude mcp get prompt_relay
```

For a separate interactive profile set its `CLAUDE_CONFIG_DIR` on both Claude commands. If the server is already registered, inspect it with `mcp get` first. Check the command and arguments. Open a fresh chat after registration. In an untrusted folder Claude Code can leave the server unchecked. The relay's restricted Claude workers never load this server.

Each host decides when to ask and whether to prompt. For automatic short questions, allow `mcp__prompt_relay__ask_codex` in [Claude Code permissions](https://code.claude.com/docs/en/permissions) and approve `review_claude` on the Codex side. The read-only discovery tools are `mcp__prompt_relay__list_chats` and `list_chats` respectively. Leave full consultations, shell permissions and media authorization separate. Only grant these permissions if you trust the two hosts to select public material. Calls use subscription quota.

On upgrade the installer adds `list_chats` to the exact original generated Codex tool list. If you maintain a custom list, add this name yourself. Start fresh sessions to refresh cached tool schemas. [Named chats](routing.md#saved-conversations) use [Claude Code session flags](https://code.claude.com/docs/en/cli-reference) and [Codex exec resume](https://developers.openai.com/codex/noninteractive). They require compatible local session storage. The Codex adapter checks the installed `state_5.sqlite` layout in read-only mode. If an upgrade changes the native format, use temporary questions until the adapter has been verified.

Remove the reverse registration with `claude mcp remove --scope user prompt_relay` for each enabled profile. Remove the matching permission rule if you added it.

## Gemini and Grok subscription clients

1. Install the native [Google Antigravity CLI](https://antigravity.google/docs/cli/headless/) or [Grok CLI](https://docs.grok.com/build/cli/reference) from the vendor on macOS. Check the provider, account, plan limits and overage settings. Use `agy login` for Google and `grok login --oauth` for Grok. Complete sign-in only in the vendor flow.
2. Run the normal installer preview. It looks for `agy` and `grok` in `~/.local/bin` and on PATH, verifies the macOS vendor signatures and records binary digests. Check the paths. The options `--agy PATH` and `--grok PATH` select executables. Use `--no-subscriptions` to exclude both. The installer does not download clients, sign you in or send prompts.
3. Choose a Gemini ID listed by `agy models` with `--gemini-model ID`. The current default is `gemini-helium-high`. Grok uses its subscription CLI default. If a binary changes, repeat your original install options with `--update`, review the preview and add `--apply`. Review the selected model again on every update.
4. Open fresh Codex and Claude Code sessions. Run these checks from Terminal.

```sh
~/.local/bin/prompt-relay providers
~/.local/bin/prompt-relay plan reconcile --public
~/.local/bin/prompt-relay plan challenge --from claude --public
```

The first command can contact the vendors for account and model information. It makes no model request. The other commands are local recommendations based on configuration. A pending sign-in still blocks delivery. Both hosts expose configured tools. A custom Codex allowlist may need an explicit change. New Codex registrations request confirmation on both calls. `auto off` hides and rejects these tools, including cached calls.

These are one-turn text routes. The optional commands `prompt-relay ask-gemini` and `prompt-relay ask-grok` read a public or invented prompt from stdin and **send it**. Each reply includes `answer`, `provider` and `model_requested`. The requested model is not independent proof of the serving model. Native history, quota and billing rules apply. See [data boundaries](../SECURITY.md). Test with a harmless invented example under your own subscription before relying on either route.

## Operating the relay

Use the full path if `~/.local/bin` is outside your PATH.

| Command | Effect |
| --- | --- |
| `prompt-relay plan draft --public` | Explain a route offline |
| `prompt-relay policy` | Print model choices and the automatic mode setting |
| `prompt-relay status` | Verify configured identities and show the next eligible profile. No model prompt |
| `prompt-relay setup a` | Connect or reconfirm one account interactively |
| `prompt-relay disable a` | Remove a slot from routing without signing it out |
| `prompt-relay auto off` | Block automatic handoffs both ways, including cached tool calls. Explicit consultation remains separate |
| `prompt-relay auto on` | Restore automatic routes. Refresh the host’s tool list |
| `prompt-relay usage a 45 --resets-in 90` | Record an observed five-hour reading of 45 percent used with a reset in 90 minutes |
| `prompt-relay check` | Check accounts and offer an optional live model test in an interactive terminal |

The router uses only enabled identities, checks eligibility before sending and skips unavailable candidates before delivery. It favors the highest recent eligible percentage used, then the most recently successful slot. Unknown usage is distinct from zero. This maintains continuity but does not estimate remaining cost. Limit reports pause the affected profile or model. Do not switch accounts to evade provider limits.

## Update or remove

Rerun the same installation command with `--update` to preview changes after reviewing new source, the binary and the chosen model IDs. Add `--apply` to write them. If a required flag is missing, use a compatible installation. Keep restricted mode and the integrity checks enabled. Keep the selected Python environment available.

To remove the integration, stop active relay jobs, remove the user-scoped Claude registration as described above, remove only the `mcp_servers.prompt_relay` section and its child tables, and remove the marked instruction blocks and only the corresponding installed `skills/prompt-relay/SKILL.md` copies after checking for local edits. Remove the launcher and installed relay modules you no longer need. Manage sign-out using the vendor’s CLI for each configuration. Preserve any account data, personal skills, downloaded projects and review folders you still need. Never delete an entire shared configuration directory merely to uninstall the relay.
