# Setup and maintenance

The [quick start](../README.md#install-on-macos) installs a single-user macOS CLI. The router expects Python 3.11 or newer. No daemon, package registry login or server deployment is required.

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
| `~/.codex/config.toml` | Optional MCP registration for five tools. A fresh registration asks for approval on model calls |
| `~/.config/prompt-relay/chats.json` | Local aliases, purposes, native session IDs, profile bindings, file metadata and delivery state. Created on the first saved handoff |
| `~/.codex/AGENTS.md` and Claude `CLAUDE.md` files | Optional managed guidance in the default and three profile configurations |
| `~/Downloads/Claude Projects` | Generated drafts, storyboards and video outputs |

`--agents` edits only the marked guidance block. Existing instructions outside the block are retained. The installer refuses a different or disabled MCP registration. Existing approval preferences remain unchanged. The optional `--idle-helper` compiles [the macOS idle helper](../relay-idle.c) with the system C compiler. Without it, the Python worker stays resident while connected.

## Connect Claude Code to Codex

Check that the Codex CLI is signed in to ChatGPT and supports the required features. To make one public question tool available in Claude Code, run the following in a trusted working directory after installing the relay.

```sh
"$HOME/.local/bin/prompt-relay" ask-codex --check
claude mcp add --scope user --transport stdio prompt_relay -- "$HOME/.local/bin/prompt-relay" serve-codex
claude mcp get prompt_relay
```

Repeat the two Claude commands with the corresponding `CLAUDE_CONFIG_DIR` for each interactive profile you want to enable. If the server is already registered, inspect it with `mcp get` first. Check the command and arguments. Open a fresh chat after registration. In an untrusted folder Claude Code can leave the server unchecked. The relay's restricted Claude workers never load this server.

Each host decides when to ask and whether to prompt. For automatic short questions, allow `mcp__prompt_relay__ask_codex` in [Claude Code permissions](https://code.claude.com/docs/en/permissions) and approve `review_claude` on the Codex side. The read-only discovery tools are `mcp__prompt_relay__list_chats` and `list_chats` respectively. Leave full consultations, shell permissions and media authorization separate. Only grant these permissions if you trust the two hosts to select public material. Calls use subscription quota.

On upgrade the installer adds `list_chats` to the exact original generated Codex tool list. If you maintain a custom list, add this name yourself. Start fresh sessions to refresh cached tool schemas. [Named chats](routing.md#saved-conversations) use [Claude Code session flags](https://code.claude.com/docs/en/cli-reference) and [Codex exec resume](https://developers.openai.com/codex/noninteractive). They require compatible local session storage. The Codex adapter checks the installed `state_5.sqlite` layout in read-only mode. If an upgrade changes the native format, use temporary questions until the adapter has been verified.

Remove the reverse registration with `claude mcp remove --scope user prompt_relay` for each enabled profile. Remove the matching permission rule if you added it.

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

To remove the integration, stop active relay jobs, remove only the `mcp_servers.prompt_relay` section and its child tables, and remove the marked instruction blocks. Remove the launcher and installed relay modules you no longer need. Manage sign-out using the vendor’s CLI for each configuration. Preserve any account data, personal skills, downloaded projects and review folders you still need. Never delete an entire shared configuration directory merely to uninstall the relay.
