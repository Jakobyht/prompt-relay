# Data boundaries and reporting

Prompt Relay runs as one macOS user. It trusts the local OS, your installed executables, account configuration and the agent that selects a brief. It is not a multi-user service or an operating-system sandbox.

## What to keep local

- Do not give the relay secrets, real customer data, private repositories, conversation history, unpublished documents or identifying details. Use a small invented example. Text filters catch some obvious patterns and can miss others. Read the brief yourself.
- Use only accounts you control and are entitled to use. Account limits and provider terms still apply. The relay never needs a password, token export or pasted sign-in code. Do not copy its configuration directory between machines.
- Automatic selection can choose any eligible profile. Only provide material suitable for every eligible destination. Stop on billing warnings, reported limits, uncertain delivery or user opt-out. Check the provider’s settings directly. Reported usage is not a spending cap.
- Keep generated code as untrusted text. Inspect it and write independent tests. Local rendering accepts a bounded JSON storyboard and a fixed set of drawing operations.

## Where data goes

| Operation | Destination and data |
| --- | --- |
| `plan` | Local recommendation using task category, flags and manual mode |
| `status` | Claude Code checks login status for configured profiles. No model prompt |
| Claude request | Anthropic receives one text brief plus fixed instructions and any selected Blender sections |
| `ask-codex --send-public` | OpenAI receives a text brief via a fresh Codex CLI session |
| `review-video --prepare` | Local sample folder. It contains actual media. Delete it when finished |
| `review-video --send` | OpenAI receives the review question, sampled frames and mono audio. The private output folder can include the question, cut hash, timestamps and feedback |
| `render` | Local files in the user's Downloads directory |

Claude Code handles its own sign-in state. The relay stores account identifiers as hashes, recent observations, stops and selection state. CLI, provider or host logs may have independent retention. Never commit runtime settings, prompt logs, generated files or real receipts.

## Reporting a concern

Use GitHub’s private vulnerability reporting option if enabled. Otherwise ask the maintainer for a private channel in a short issue with no sensitive details. Include a synthetic reproduction, environment versions and the expected behavior. Keep credentials and personal information out of public issues.
