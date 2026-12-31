"""Local examples of the handoff contract. No task text, accounts, network or model calls."""

import argparse
import json

# Keep these machine-readable so a host can explain the choice without a second model.
LOCAL = "Keep the work in this session."
RULES = {
    "reconcile": (
        "ask_gemini",
        {},
        "Compare two supplied accounts. Check each difference against the text.",
    ),
    "challenge": ("ask_grok", {}, "Ask for a competing hypothesis. Test its prediction locally."),
    "routine": ("local", {}, "Handle small edits, calculations and simple facts locally."),
    "private": (
        "local",
        {},
        "Keep personal data, repositories, credentials and chat history local.",
    ),
    "research": ("local", {}, "Check current primary sources directly."),
    "test": ("local", {}, "Run the decisive local test before seeking an opinion."),
    "status": ("claude_status", {}, "Check eligibility only when you need account status."),
    "assist": (
        "review_claude",
        {},
        "Ask one useful independent question. Check the inline answer.",
    ),
    "draft": (
        "create_with_claude",
        {"kind": "writing"},
        "Delegate one substantial independent draft. Edit and check claims.",
    ),
    "analysis": (
        "create_with_claude",
        {"kind": "analysis"},
        "Give one self-contained problem. Verify assumptions and calculations.",
    ),
    "code": (
        "create_with_claude",
        {"kind": "code"},
        "Use an invented interface. Inspect the result as text. Implement and test locally.",
    ),
    "data": (
        "create_with_claude",
        {"kind": "data"},
        "Specify a schema. Validate the output and its meaning.",
    ),
    "motion": (
        "create_with_claude",
        {"kind": "video"},
        "2D motion graphics only. Check the storyboard, decode the file and review the mix.",
    ),
    "storyboard": (
        "create_with_claude",
        {"kind": "data", "model": "opus"},
        "Request timed teaching beats and visible actions. Check facts and timing locally.",
    ),
    "blender": (
        "create_with_claude",
        {"kind": "data", "skill": "cinematic-blender", "model": "opus"},
        "Ask for a shot plan or dimensions. Model, render and inspect locally.",
    ),
    "decision": (
        "review_claude",
        {"focus": "design"},
        "Use for an unresolved consequential choice. Independently test the strongest objection.",
    ),
    "logic": (
        "review_claude",
        {"focus": "logic"},
        "Ask for a counterexample after local checks. Verify it.",
    ),
    "consult": ("ask_claude", {}, "Use only for an explicit request to ask Claude."),
}
TASKS = tuple(RULES) + ("preview", "automation")


def plan(
    task,
    *,
    origin="codex",
    public=False,
    approved=False,
    nested=False,
    local_only=False,
    auto=True,
    decisive_test=False,
    providers=(),
):
    """Report one candidate action. A recommendation never authorizes or sends anything."""

    def result(action, reason, params=None):
        return {"action": action, "arguments": params or {}, "reason": reason, "sent": False}

    if task not in TASKS or origin not in ("codex", "claude", "grok", "gemini"):
        raise ValueError("Unsupported task or origin")
    if nested or local_only:
        return result("local", "No chains or opt-out overrides. " + LOCAL)
    if task == "status":
        return result("claude_status", RULES[task][2])
    if task in ("private", "routine", "research", "test") or decisive_test:
        return result("local", RULES["test" if decisive_test else task][2])
    if task == "preview":
        if origin == "claude" and approved:
            return result(
                "review-video --send",
                "Send only the authorized cut and question. Verify edits against the same timestamps.",
            )
        return result(
            "local",
            "Review locally. Sending a cut requires authorization and a producing Claude session.",
        )
    if not public:
        return result("local", "Only use self-contained public or invented material.")
    if origin in ("grok", "gemini"):
        target = {
            "reconcile": "gemini",
            "challenge": "grok",
            "decision": "claude",
            "logic": "claude",
            "code": "codex",
            "automation": "codex",
            "assist": "codex",
        }.get(task)
        if not auto or origin not in providers or target is None or target == origin:
            return result("local", LOCAL)
        if target != "claude" and target not in providers:
            return result("local", LOCAL)
        return result(
            f"consult --from {origin} {target}", "One short independent check. Verify locally."
        )
    if task in ("reconcile", "challenge"):
        action, _, reason = RULES[task]
        if not auto or action[4:] not in providers:
            return result("local", "Subscription route disabled or unconfigured. " + LOCAL)
        return result(action, reason)
    if origin == "claude":
        if auto and task in ("assist", "logic", "automation", "decision", "code"):
            return result("ask_codex", "Send one short question. Verify the inline answer locally.")
        if approved and task in ("consult", "assist", "logic", "automation", "decision", "code"):
            return result(
                "ask-codex --send-public",
                "Use one explicitly requested check. Validate the answer locally.",
            )
        return result("local", "Keep ownership in Claude. No automatic route for this case.")
    if task == "consult":
        if not approved:
            return result("local", "Direct Claude consultation needs an explicit request.")
    elif not auto:
        return result("local", "Automatic creation and review are off.")
    action, params, reason = RULES["logic" if task == "automation" else task]
    return result(action, reason, dict(params))


def main(auto=True, providers=()):
    p = argparse.ArgumentParser(prog="prompt-relay plan", description=__doc__)
    p.add_argument("task", choices=TASKS)
    p.add_argument(
        "--from", dest="origin", choices=("codex", "claude", "grok", "gemini"), default="codex"
    )
    p.add_argument("--public", action="store_true", help="The isolated brief is public or invented")
    p.add_argument(
        "--approved",
        action="store_true",
        help="An explicit consultation or this exact media handoff was authorized",
    )
    p.add_argument("--nested", action="store_true", help="Already a delegated worker")
    p.add_argument("--local-only", action="store_true", help="User opted out")
    p.add_argument("--decisive-test", action="store_true", help="A local check can settle it")
    print(json.dumps(plan(**vars(p.parse_args()), auto=auto, providers=providers), indent=2))
