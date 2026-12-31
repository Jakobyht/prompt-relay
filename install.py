"""Install a private per-user copy of Prompt Relay. No downloads or model calls."""

import argparse
import fcntl
import hashlib
import json
import os
import pwd
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
MODULES = (
    "doctor.py",
    "subscriptions.py",
    "production.py",
    "motion.py",
    "review_video.py",
    "ask_codex.py",
    "plan.py",
    "chats.py",
    "relay.py",
)
BEGIN = "<!-- prompt-relay:start -->"
END = "<!-- prompt-relay:end -->"


def executable(name):
    candidate = shutil.which(name)
    if not candidate:
        raise ValueError(f"Cannot find {name}. Specify an installed executable.")
    p = Path(candidate).resolve(strict=True)
    s = p.stat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid not in (0, os.getuid()) or s.st_mode & 0o022:
        raise ValueError("Choose a trusted, owner-controlled executable.")
    return p


def check_claude(binary):
    # This is a compatibility check on an executable the user already trusts.
    with binary.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    with tempfile.TemporaryDirectory() as d:
        result = subprocess.run(
            [binary, "--help"],
            check=False,
            cwd=d,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=40,
            text=True,
            env={
                "HOME": d,
                "CLAUDE_CONFIG_DIR": d,
                "PATH": os.defpath,
                "DISABLE_AUTOUPDATER": "1",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            },
        )
    flags = (
        "--restricted",
        "--safe-mode",
        "--no-session-persistence",
        "--no-chrome",
        "--disable-slash-commands",
        "--strict-mcp-config",
        "--permission-prompts",
        "--tools",
    )
    missing = [flag for flag in flags if flag not in result.stdout + result.stderr]
    if result.returncode or missing:
        raise ValueError(
            "Incompatible Claude Code build. Check these flags before installing "
            + ", ".join(missing)
        )
    return digest


def agent_block(text, template):
    block = BEGIN + "\n" + template.strip() + "\n" + END
    if BEGIN not in text and END not in text:
        return text + ("\n\n" if text and not text.endswith("\n\n") else "") + block + "\n"
    if text.count(BEGIN) != 1 or text.count(END) != 1 or text.index(BEGIN) >= text.index(END):
        raise ValueError("Inconsistent Prompt Relay instruction markers. Existing file preserved.")
    return text.split(BEGIN)[0] + block + text.split(END)[1]


DEFAULT_TOOLS = [
    "claude_status",
    "review_claude",
    "ask_claude",
    "create_with_claude",
    "list_chats",
    "ask_gemini",
    "ask_grok",
]


def mcp_config(text, app):
    current = tomllib.loads(text).get("mcp_servers", {}).get("prompt_relay")
    args = ["-I", "-S", str(app / "relay.py"), "serve"]
    if current is not None:
        if (
            current.get("args") != args
            or current.get("command") != sys.executable
            or not current.get("enabled", True)
        ):
            raise ValueError(
                "A different or disabled prompt_relay entry exists. Existing configuration preserved."
            )
        # Only migrate the generated allowlists. Preserve custom limits and per-tool approvals.
        allowed = current.get("enabled_tools")
        if allowed in (DEFAULT_TOOLS[:4], DEFAULT_TOOLS[:5]):
            head, header, tail = text.partition("[mcp_servers.prompt_relay]\n")
            body, separator, rest = tail.partition("\n[")
            old = "enabled_tools = " + json.dumps(allowed)
            if header and old in body.splitlines():
                body = body.replace(old, "enabled_tools = " + json.dumps(DEFAULT_TOOLS), 1)
                updated = head + header + body + separator + rest
                current["enabled_tools"] = DEFAULT_TOOLS
                approvals = current.setdefault("tools", {})
                for tool in DEFAULT_TOOLS[5:]:
                    if tool not in approvals:
                        updated += (
                            f'\n[mcp_servers.prompt_relay.tools.{tool}]\napproval_mode = "prompt"\n'
                        )
                        approvals[tool] = {"approval_mode": "prompt"}
                if tomllib.loads(updated)["mcp_servers"]["prompt_relay"] != current:
                    raise ValueError(
                        "Check existing registration. Could not migrate tool names safely."
                    )
                return updated
        return text
    # Ask for confirmation by default. Existing operator preferences always win.
    block = f"""[mcp_servers.prompt_relay]
command = {json.dumps(sys.executable)}
args = {json.dumps(args)}
cwd = {json.dumps(str(app))}
startup_timeout_sec = 30
tool_timeout_sec = 1800
enabled_tools = {json.dumps(DEFAULT_TOOLS)}
"""
    for tool in ("ask_claude", "create_with_claude", "review_claude", *DEFAULT_TOOLS[5:]):
        block += f'\n[mcp_servers.prompt_relay.tools.{tool}]\napproval_mode = "prompt"\n'
    result = text + ("\n\n" if text else "") + block
    tomllib.loads(result)
    return result


def current(path):
    if path.resolve() != path:
        raise ValueError(f"Refusing a linked path {path.name}")
    if not path.exists():
        return None
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o022:
        raise ValueError(f"Unexpected owner or permissions for {path.name}")
    return path.read_bytes()


def private_mkdir(path):
    """Create each missing directory privately, including intermediate profile folders."""
    missing = []
    while not path.exists():
        missing.append(path)
        path = path.parent
    for folder in reversed(missing):
        folder.mkdir(mode=0o700)


def atomic(path, body, mode):
    private_mkdir(path.parent)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(body)
        tmp.flush()
        os.fchmod(tmp.fileno(), mode)
        os.fsync(tmp.fileno())
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def needs_reverse(home):
    """Check only the named user registration. Claude Code owns writes to this file."""
    raw = current(home / ".claude.json")
    if raw is None:
        return True
    try:
        servers = json.loads(raw).get("mcpServers", {})
        if not isinstance(servers, dict):
            raise TypeError
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Check Claude Code user settings or use --no-reverse.") from None
    if "prompt_relay" not in servers:
        return True
    entry = servers["prompt_relay"]
    if (
        not isinstance(entry, dict)
        or entry.get("type", "stdio") != "stdio"
        or entry.get("command") != str(home / ".local/bin/prompt-relay")
        or entry.get("args") != ["serve-codex"]
        or entry.get("disabled")
    ):
        raise ValueError(
            "Conflicting Claude Code registration preserved. Review it or use --no-reverse."
        )
    return False


def register_reverse(home, claude):
    # Avoid loading project settings or starting servers for a health check.
    if not needs_reverse(home):
        return
    with tempfile.TemporaryDirectory() as directory:
        command = [
            claude,
            "mcp",
            "add",
            "--scope",
            "user",
            "--transport",
            "stdio",
            "prompt_relay",
            "--",
            str(home / ".local/bin/prompt-relay"),
            "serve-codex",
        ]
        try:
            result = subprocess.run(
                command,
                check=False,
                cwd=directory,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=40,
                env={
                    "HOME": str(home),
                    "PATH": os.defpath,
                    "DISABLE_AUTOUPDATER": "1",
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                },
            )
        except (OSError, subprocess.SubprocessError):
            raise ValueError("Claude Code registration uncertain. Check docs/setup.md.") from None
    if result.returncode or needs_reverse(home):
        raise ValueError("Claude Code registration unconfirmed. Check docs/setup.md.")


def install(
    home,
    runtime,
    *,
    register=True,
    agents=True,
    reverse=True,
    update=False,
    apply=False,
    helper=None,
):
    """Plan all writes before committing any. Keep credentials, routing state and unrelated settings intact."""
    app = home / ".local/share/prompt-relay"
    root = home / ".config/prompt-relay"
    changes = []
    for folder in (app, root, *(root / k for k in ("a", "b", "c", "empty"))):
        if folder.resolve() != folder:
            raise ValueError("Refusing a linked installation directory.")
        if folder.exists():
            s = folder.stat()
            if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077:
                raise ValueError(f"Expected a private user-owned directory {folder}")

    def add(path, body, mode=0o600, merge=False):
        old = current(path)
        if old == body:
            return
        if old is not None and not (merge or update):
            raise ValueError(f"{path} differs. Inspect it before using --update.")
        changes.append(
            (path, old, body, path.stat().st_mode & 0o777 if old is not None else mode, mode)
        )

    def edit(path, transform):
        text = (current(path) or b"").decode("utf-8")
        add(path, transform(text).encode(), merge=True)

    for name in MODULES:
        add(app / name, (SOURCE / name).read_bytes())
    add(app / "runtime.json", (json.dumps(runtime, indent=2, sort_keys=True) + "\n").encode())
    if helper:
        add(app / "relay-idle", helper, 0o700)
    wrapper = (
        "#!/bin/sh\nexec "
        + shlex.join([sys.executable, "-I", "-S", str(app / "relay.py")])
        + ' "$@"\n'
    )
    add(home / ".local/bin/prompt-relay", wrapper.encode(), 0o700)
    notes = (SOURCE / "relay.md").read_bytes()
    if hashlib.sha256(notes).hexdigest() not in (SOURCE / "relay.py").read_text():
        raise ValueError("Blender notes differ from the approved version.")
    for slot in "abc":
        add(root / slot / "skills/cinematic-blender/references/relay.md", notes)
    if register:
        edit(home / ".codex/config.toml", lambda text: mcp_config(text, app))
    if agents:
        override = home / ".codex/AGENTS.override.md"
        codex_doc = override if (current(override) or b"").strip() else home / ".codex/AGENTS.md"
        codex_text = (SOURCE / "agents/AGENTS.md").read_text()
        claude_text = (SOURCE / "agents/CLAUDE.md").read_text()
        skill = (SOURCE / "agents/prompt-relay/SKILL.md").read_bytes()
        edit(codex_doc, lambda old: agent_block(old, codex_text))
        add(home / ".agents/skills/prompt-relay/SKILL.md", skill)
        for folder in (home / ".claude", *(root / k for k in "abc")):
            edit(folder / "CLAUDE.md", lambda old: agent_block(old, claude_text))
            add(folder / "skills/prompt-relay/SKILL.md", skill)

        for provider, folder in (("grok", home / ".grok"), ("gemini", home / ".gemini/config")):
            if provider in runtime.get("subscriptions", {}):
                add(
                    folder / "rules/prompt-relay.md",
                    (SOURCE / "agents" / (provider + ".md")).read_bytes(),
                )
                add(folder / "skills/prompt-relay/SKILL.md", skill)

    connect = (
        register
        and reverse
        and (runtime.get("codex") or runtime.get("subscriptions"))
        and needs_reverse(home)
    )
    planned = [c[0] for c in changes]
    if connect:
        planned.append(home / ".claude.json")
    if not apply or not planned:
        return planned
    private_mkdir(root)
    fd = os.open(root / "request.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        done = []
        try:
            for path, old, body, prev, mode in changes:
                if current(path) != old:
                    raise ValueError(f"{path.name} changed during installation.")
                atomic(path, body, mode)
                done.append((path, old, prev))
            if connect:
                # Final operation. Never restore Claude settings from a stale snapshot.
                register_reverse(home, runtime["claude"])
        except BaseException:
            for path, old, prev in reversed(done):
                if old is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic(path, old, prev)
            raise
    return planned


def model_id(value):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{1,95}", value):
        raise argparse.ArgumentTypeError("Use a concrete model ID.")
    return value


def subscription_clients(home, agy=None, grok=None, gemini_model="gemini-helium-high"):
    """Never run a similarly named program discovered on PATH. Require vendor signatures."""
    clients = {}
    for provider, name, selected, team in (
        ("gemini", "agy", agy, "EQHXZ8M8AV"),
        ("grok", "grok", grok, "5Y6N3AJ54S"),
    ):
        local = home / ".local/bin" / name
        candidate = selected or (str(local) if local.is_file() else shutil.which(name))
        if not candidate:
            continue
        binary = executable(candidate)
        check = subprocess.run(
            [
                "/usr/bin/codesign",
                "--verify",
                "--strict",
                f'-R=anchor apple generic and certificate leaf[subject.OU] = "{team}"',
                binary,
            ],
            check=False,
            capture_output=True,
            timeout=30,
            stdin=subprocess.DEVNULL,
        )
        if check.returncode:
            if selected:
                raise ValueError(f"Unverified {name} executable.")
            print(f"Skipping {name}. Unexpected code signature.")
            continue
        with binary.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        clients[provider] = {"path": str(binary), "sha256": digest}
        if provider == "gemini":
            if not gemini_model.startswith("gemini-"):
                raise ValueError("Select an exact Gemini ID from agy models.")
            clients[provider]["model"] = gemini_model
    return clients


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--claude", default="claude", help="Trusted, installed native Claude Code executable"
    )
    p.add_argument(
        "--opus-model",
        type=model_id,
        help="Exact Claude model ID. Fresh install default is claude-opus-5-6",
    )
    p.add_argument(
        "--fable-model", type=model_id, help="Optional second model ID for exceptional checks"
    )
    p.add_argument("--agy", help="Path to the Google Antigravity CLI")
    p.add_argument(
        "--gemini-model",
        type=model_id,
        default="gemini-helium-high",
        help="Gemini ID from agy models",
    )
    p.add_argument("--grok", help="Path to the native Grok CLI")
    p.add_argument(
        "--no-subscriptions", action="store_true", help="Exclude optional Gemini and Grok clients"
    )
    p.add_argument("--codex", help="Installed Codex executable for reverse handoffs")
    p.add_argument(
        "--codex-model", type=model_id, help="Optional Codex model ID, otherwise use CLI default"
    )
    p.add_argument(
        "--register",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Register both MCP directions by default. --no-register leaves both alone.",
    )
    p.add_argument(
        "--no-reverse", action="store_true", help="Skip the Claude Code user MCP registration."
    )
    p.add_argument(
        "--agents",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Install the host instructions and skill by default. --no-agents leaves them alone.",
    )
    p.add_argument(
        "--idle-helper", action="store_true", help="Build optional macOS idle helper with cc"
    )
    p.add_argument(
        "--update", action="store_true", help="Replace changed relay-owned files after review"
    )
    p.add_argument("--apply", action="store_true", help="Write the proposed changes")
    args = p.parse_args()
    if sys.platform != "darwin" or os.getuid() == 0:
        p.error("Install on macOS as your own user.")
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    existing = current(home / ".local/share/prompt-relay/runtime.json")
    previous = json.loads(existing) if existing else {}
    if not args.opus_model:
        args.opus_model = previous.get("models", {}).get("opus", "claude-opus-5-6")
    print(f"Requested Opus ID {args.opus_model}. Verify model access separately.")

    def discover(name):
        return shutil.which(name) or (
            str(home / ".local/bin" / name) if (home / ".local/bin" / name).is_file() else None
        )

    claude = executable(
        (discover("claude") or "claude") if args.claude == "claude" else args.claude
    )
    codex = args.codex or discover("codex")
    runtime = {
        "claude": str(claude),
        "sha256": check_claude(claude),
        "models": {"opus": args.opus_model},
        "codex_model": args.codex_model,
        "codex": str(executable(codex)) if codex else None,
    }
    if not args.no_subscriptions:
        clients = subscription_clients(home, args.agy, args.grok, args.gemini_model)
        if clients:
            runtime["subscriptions"] = clients
            for provider, client in clients.items():
                print(f"Optional {provider} subscription client at {client['path']}")
            print("Run prompt-relay providers after installation to check sign-ins.")
    if args.fable_model:
        runtime["models"]["fable"] = args.fable_model
    helper = None
    if args.idle_helper:
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "idle"
            subprocess.run(
                [
                    "/usr/bin/cc",
                    "-O2",
                    "-DRELAY_PYTHON=" + json.dumps(sys.executable),
                    str(SOURCE / "relay-idle.c"),
                    "-o",
                    str(output),
                ],
                check=True,
            )
            helper = output.read_bytes()
    changes = install(
        home,
        runtime,
        register=args.register,
        agents=args.agents,
        reverse=not args.no_reverse,
        update=args.update,
        apply=args.apply,
        helper=helper,
    )
    print("Applied changes" if args.apply else "Preview only. Use --apply to install.")
    for path in changes:
        print(path.relative_to(home))
    if not changes:
        print("Already up to date.")
    if args.agents:
        print("Routing instructions and prompt-relay skills included for Codex and Claude Code.")
    else:
        print("Host guidance unchanged.")
    if not args.register:
        print("Both MCP registrations unchanged.")
    elif args.no_reverse or not (codex or runtime.get("subscriptions")):
        print("Claude Code reverse registration skipped. See docs/setup.md.")
    else:
        print(
            "Includes Claude Code user registration via claude mcp add. Approval settings preserved."
        )
    if args.apply:
        print(
            "Check ~/.local/bin/prompt-relay doctor. Finish personal sign-ins and start fresh sessions."
        )


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        sys.exit(f"Install stopped. {e}")
