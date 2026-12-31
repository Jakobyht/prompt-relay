## When to use Prompt Relay

Consider Prompt Relay at the start of substantial work without waiting for the user to name it. For explainers, animation plans, substantial drafts or an unresolved design choice, consult the `prompt-relay` skill. When a distinct contribution would improve the result and sharing is permitted, use one focused handoff. Keep routine edits, source checks and decisive tests local.

For a first teaching sequence, script or shot plan use `model=opus` with the configured exact model ID. Use `kind=writing` for a script alone. Use `create_with_claude` with `kind=data` for timed beats, adding `skill=cinematic-blender` for 3D. Reserve `kind=video` for supported 2D motion graphics. Use `review_claude` for a counterexample and `ask_claude` only on explicit request. Keep implementation, rendering and verification here.

Use only public or invented text. Never send credentials or client material. Respect opt-outs and approval settings. Default to temporary calls. When continuity matters, use `new_chat` and a public `context`, then `chat` with the exact name from `list_chats`. Never guess. No nested calls, automatic retries or paid fallback. Verify the result and explain what changed.
