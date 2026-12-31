"""Summarize installation and subscription preflights. Never request model output."""

import json
import subprocess
import sys
import tomllib


def read(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""


def configured(home, reverse):
    """Report registration separately from auth. Do not execute arbitrary config commands."""
    try:
        if reverse:
            server = json.loads(read(home / ".claude.json"))["mcpServers"]["prompt_relay"]
            valid = (
                server.get("type", "stdio") == "stdio"
                and server.get("command") == str(home / ".local/bin/prompt-relay")
                and server.get("args") == ["serve-codex"]
                and not server.get("disabled")
            )
        else:
            server = tomllib.loads(read(home / ".codex/config.toml"))["mcp_servers"]["prompt_relay"]
            valid = (
                server.get("command") == sys.executable
                and server.get("args")
                == ["-I", "-S", str(home / ".local/share/prompt-relay/relay.py"), "serve"]
                and server.get("enabled", True)
            )
        return server if valid else {}
    except (ValueError, KeyError, TypeError, AttributeError):
        return {}


def hosts(ctx):
    home = ctx.home
    override = home / ".codex/AGENTS.override.md"
    result = {}
    for reverse, name, doc, skills in (
        (
            False,
            "codex",
            override if read(override).strip() else home / ".codex/AGENTS.md",
            home / ".agents",
        ),
        (True, "claude", home / ".claude/CLAUDE.md", home / ".claude"),
    ):
        server = configured(home, reverse)
        tools = ctx.dispatch("tools/list", {}, reverse=reverse)["tools"]
        report = [t["name"] for t in tools]
        allowed = server.get("enabled_tools", report)
        disabled = server.get("disabled_tools", [])
        content = read(doc)
        result[name] = {
            "instructions": all(
                content.count(f"<!-- prompt-relay:{tag} -->") == 1 for tag in ("start", "end")
            ),
            "skill": "name: prompt-relay" in read(skills / "skills/prompt-relay/SKILL.md"),
            "registered": bool(server),
            "configured_tools": [
                tool for tool in report if server and tool in allowed and tool not in disabled
            ],
        }
    for name, folder in (("gemini", home / ".gemini/config"), ("grok", home / ".grok")):
        if name in ctx.config.get("subscriptions", {}):
            result[name] = {
                "instructions": "prompt-relay consult" in read(folder / "rules/prompt-relay.md"),
                "skill": "name: prompt-relay" in read(folder / "skills/prompt-relay/SKILL.md"),
                "transport": "CLI via consult",
            }
    return result


def report(ctx):
    checks = ctx.status(ctx.config.get("subscriptions", {}))
    if ctx.config.get("codex"):
        try:
            ctx.codex.query(None)
            checks["codex"] = {"status": "ChatGPT login and CLI flags confirmed"}
        except (ctx.codex.Unavailable, OSError, subprocess.SubprocessError, ValueError):
            checks["codex"] = {"status": "Check codex login and CLI compatibility"}
    else:
        checks["codex"] = {"status": "CLI not configured"}
    try:
        ready = bool(ctx.run("claude_status", {}).get("next_profile"))
        status = "Eligible profile" if ready else "No eligible profile. Check status and setup a"
    except (ctx.stop, OSError, ValueError, subprocess.SubprocessError):
        status = "Check Claude installation, profile and relay lock"
    checks["claude"] = {"status": status, "model": ctx.config.get("models", {}).get("opus")}
    return {
        "automatic_handoffs": ctx.policy()["auto_enabled"],
        "hosts": hosts(ctx),
        "subscriptions": checks,
        "live_replies_tested": False,
        "note": "Checks configuration and account status only. Start fresh sessions to confirm discovery.",
    }
