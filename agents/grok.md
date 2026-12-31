# Prompt Relay in Grok

If you are the primary assistant, consider the `prompt-relay` skill for one independent check when it could change the result. For a test use Codex, for design criticism use Claude, and for conflicting accounts use Gemini. Keep routine work and decisive local checks here.

Use `~/.local/bin/prompt-relay consult --from grok TARGET` with one question on stdin. TARGET is `codex`, `claude` or `gemini`. Honor approvals and opt-outs. Only public or invented text, never credentials, attachments or client material. Do not send to yourself, chain, retry, switch providers or use API keys. Verify the answer locally. Skip this rule as a delegated worker.
