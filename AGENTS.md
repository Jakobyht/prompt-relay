# Install Prompt Relay for the current macOS user

Follow this playbook when the user asks you to get this repository set up. A request to review, clone only, or develop the project leaves host settings untouched. Use a local session with access to the intended Mac. Never configure a remote sandbox in place of the user's machine.

## Inspect and preview

1. Check that the source is `https://github.com/Jakobyht/prompt-relay`. Inspect `install.py`, `agents/` and `SECURITY.md`. Use a clean checkout, preferably outside another project. Respect existing user and organization restrictions.
2. Locate a trusted Python 3.11+ interpreter and native Claude Code. Check for Codex, Google Antigravity (`agy`) and Grok (`grok`) on PATH and in `~/.local/bin`. Use their official installation instructions for missing requested clients. Obtain any required software-install permissions. Avoid installing optional media dependencies for text-only use. Never acquire subscriptions, enable extra usage, export credentials or substitute API access.
3. Check for nonstandard host homes such as `CODEX_HOME`, `CLAUDE_CONFIG_DIR` or `GROK_HOME`. If the standard locations in [setup](docs/setup.md) are wrong for this user, resolve that difference before writing. If an existing installation is customized, use its own `doctor` command first when available. Preserve its model pins, private-text policy and any custom files.
4. From the repository run the preview below. Use the same trusted interpreter throughout. Optional path selectors are `--claude`, `--codex`, `--agy` and `--grok`. Fresh installs request `claude-opus-5-6` and `gemini-helium-high`. Supply a different exact supported ID only when the user has selected it. Model availability remains unverified until checked.

```sh
python3 -IS -B install.py
```

## Install and verify

For an authorized install, inspect the preview and proceed with the same options plus `--apply`. Use the installer to add the marked sections, standalone rules, skills and tool registrations. Leave unrelated instructions, approval settings, account files and existing skills intact. Never replace a complete instruction file or edit a vendor system prompt. On a conflict, preserve the original and report the exact conflict. Do not force an overwrite with `--update` during first setup.

```sh
python3 -IS -B install.py --apply
python3 -IS -B install.py
~/.local/bin/prompt-relay doctor
~/.local/bin/prompt-relay plan storyboard --public
~/.local/bin/prompt-relay plan routine --public
```

- A second preview should show no pending changes. Expect an Opus storyboard proposal when enabled and local handling for the routine case. Neither command sends text. Check the host and subscription sections of `doctor` separately. Keep manual-only mode if already set.
- If Claude has no connected profile, offer to open `~/.local/bin/prompt-relay setup a` in the user's own interactive Terminal. The owner completes sign-in and checks billing personally. Never type a billing confirmation for them. Do not replace an existing profile. For an installed client awaiting sign-in, use its own flow, `codex login`, `agy login` or `grok login --oauth`. Leave codes and passwords in the vendor flow.
- After sign-in, rerun `doctor`. Have the user open fresh sessions in the hosts they use. Check available tools or skills there without sending a question. Codex and Claude Code use MCP. Grok and Gemini use the shell command in their new rule. Existing sessions may cache old instructions.
- Report installed hosts, available routes, sign-ins or permissions still needed and anything unverified. Keep the report free of personal identifiers. Do not send live prompts as part of setup. The public release permits only public or invented text.

## Development

Keep tests offline and use synthetic accounts. Run the suites listed in [README.md](README.md) and `python3 -IS -B test_subscriptions.py`.
