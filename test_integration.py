"""Local installation and routing tests. No vendor binary or subscription required."""

import hashlib
import importlib.util
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


installer = module("install")
routes = module("plan")
ask = module("ask_codex")
relay = module("relay")


class RoutingTests(unittest.TestCase):
    def test_storyboard_selection(self):
        plan = routes.plan("storyboard", public=True)
        self.assertEqual(plan["action"], "create_with_claude")
        self.assertEqual(plan["arguments"], {"kind": "data", "model": "opus"})
        self.assertFalse(plan["sent"])
        for options in (
            {},
            {"public": True, "origin": "claude"},
            {"public": True, "local_only": True},
            {"public": True, "nested": True},
            {"public": True, "decisive_test": True},
            {"public": True, "auto": False},
        ):
            self.assertEqual(routes.plan("storyboard", **options)["action"], "local")

    def test_only_bounded_handoffs(self):
        for task, kind in (
            ("draft", "writing"),
            ("blender", "data"),
            ("motion", "video"),
            ("analysis", "analysis"),
            ("code", "code"),
            ("data", "data"),
        ):
            with self.subTest(task=task):
                a = routes.plan(task, public=True)
                self.assertEqual(a["action"], "create_with_claude")
                self.assertEqual(a["arguments"]["kind"], kind)
                self.assertFalse(a["sent"])
        self.assertEqual(
            routes.plan("blender", public=True)["arguments"]["skill"], "cinematic-blender"
        )
        for task in ("logic", "automation", "decision"):
            self.assertEqual(routes.plan(task, public=True)["action"], "review_claude")

    def test_direct_consultations_require_an_explicit_request(self):
        for origin, action in (("codex", "ask_claude"), ("claude", "ask-codex --send-public")):
            self.assertEqual(routes.plan("consult", origin=origin, public=True)["action"], "local")
            self.assertEqual(
                routes.plan("consult", origin=origin, approved=True)["action"], "local"
            )
            self.assertEqual(
                routes.plan("consult", origin=origin, public=True, approved=True)["action"], action
            )
        self.assertEqual(routes.plan("preview", origin="claude")["action"], "local")
        self.assertEqual(
            routes.plan("preview", origin="claude", approved=True)["action"], "review-video --send"
        )
        self.assertEqual(
            routes.plan("automation", origin="claude", auto=False, approved=True, public=True)[
                "action"
            ],
            "ask-codex --send-public",
        )
        self.assertEqual(routes.plan("preview", approved=True)["action"], "local")

    def test_low_effort_auto_routes(self):
        for origin, action in (("claude", "ask_codex"), ("codex", "review_claude")):
            for task in ("assist", "logic", "automation", "decision"):
                plan = routes.plan(task, origin=origin, public=True)
                self.assertEqual(plan["action"], action)
                self.assertFalse(plan["sent"])
                for args in (
                    {},
                    {"public": True, "auto": False},
                    {"public": True, "decisive_test": True},
                ):
                    self.assertEqual(routes.plan(task, origin=origin, **args)["action"], "local")

    def test_local_and_manual_boundaries(self):
        for task in routes.TASKS:
            for origin in ("claude", "codex"):
                for flag in ("nested", "local_only"):
                    self.assertEqual(
                        routes.plan(
                            task, origin=origin, public=True, approved=True, **{flag: True}
                        )["action"],
                        "local",
                    )
        for task in ("private", "routine", "research", "test"):
            self.assertEqual(routes.plan(task, public=True, approved=True)["action"], "local")
        self.assertEqual(routes.plan("draft", auto=False, public=True)["action"], "local")
        self.assertEqual(routes.plan("logic", decisive_test=True, public=True)["action"], "local")
        self.assertEqual(routes.plan("logic")["action"], "local")
        self.assertEqual(
            routes.plan("consult", public=True, approved=True, auto=False)["action"], "ask_claude"
        )

    def test_reverse_contract(self):
        for item in ("", "user@example.invalid", "https://example.org", "~/private", "x" * 3501):
            with self.assertRaises(ValueError):
                ask.validate(item)
        with (
            patch.object(sys, "argv", ["ask-codex", "--send-public"]),
            patch.dict(os.environ, CODEX_THREAD_ID="nested"),
            patch.object(sys, "stdin", io.StringIO("Public prompt")),
            patch.object(ask.sp, "run") as call,
        ):
            with self.assertRaisesRegex(SystemExit, "nested"):
                ask.run()
            call.assert_not_called()


class ReverseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        m = patch.multiple(relay, ROOT=base / "config", APP=base / "app", HOME=base)
        m.start()
        self.addCleanup(m.stop)
        relay.directories()
        module_patch = patch.object(relay, "local_module", return_value=ask)
        module_patch.start()
        self.addCleanup(module_patch.stop)

    def call(self, args, name="ask_codex"):
        return relay.dispatch("tools/call", {"name": name, "arguments": args}, reverse=True)

    def native_session(self):
        sid = str(uuid.uuid4())
        cfg = relay.HOME / ".codex"
        path = cfg / "sessions" / ("test-" + sid + ".jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic original\n")
        db = sqlite3.connect(cfg / "state_5.sqlite")
        self.addCleanup(db.close)
        db.execute("create table if not exists threads (id text,rollout_path text,archived int)")
        db.execute("insert into threads values (?,?,0)", (sid, str(path)))
        db.commit()
        return sid, path, db

    def test_named_codex_exact_id_and_turn(self):
        sid, path, db = self.native_session()
        sends = []

        def fake(cmd, **opts):
            if "login" in cmd:
                reply = "Logged in using ChatGPT"
            elif "--help" in cmd:
                reply = " ".join(ask.FLAGS + ["--disable", "--json", "--cd"])
            elif "features" in cmd:
                reply = "\n".join(f"{f} false" for f in ask.OFF)
            else:
                sends.append(cmd)
                self.assertNotIn("--ephemeral", cmd)
                self.assertIn("--json", cmd)
                self.assertIn("read-only", cmd)
                self.assertNotIn("--last", cmd)
                self.assertIn('model_reasoning_effort="low"', cmd)
                for flag in ask.OFF:
                    self.assertIn(flag, cmd)
                if len(sends) == 1:
                    self.assertIn("Queue testing", opts["input"])
                    self.assertNotIn("resume", cmd)
                else:
                    self.assertEqual(cmd[-3:], ["resume", sid, "-"])
                    self.assertNotIn("--no-subagents", cmd)
                    self.assertNotIn("Queue testing", opts["input"])
                with path.open("a") as f:
                    f.write("next turn\n")
                reply = "\n".join(
                    json.dumps(e)
                    for e in [
                        {"type": "thread.started", "thread_id": sid},
                        {
                            "type": "item.completed",
                            "item": {
                                "type": "error",
                                "message": "Failed to read global AGENTS.md instructions from fixture: Operation not permitted",
                            },
                        },
                        {"type": "turn.started"},
                        {
                            "type": "item.completed",
                            "item": {"type": "agent_message", "text": "Reply " + str(len(sends))},
                        },
                        {"type": "turn.completed"},
                    ]
                )
            return subprocess.CompletedProcess(cmd, 0, reply, "")

        with patch.object(ask.sp, "run", side_effect=fake), patch.dict(os.environ, {}, clear=True):
            a = self.call({"new_chat": "queue", "context": "Queue testing", "prompt": "Initial"})
            b = self.call({"chat": "queue", "prompt": "Follow up"})
            self.assertFalse(a["isError"], a)
            self.assertFalse(b["isError"], b)
            answer = json.loads(b["content"][0]["text"])
            self.assertEqual(
                (answer["chat"], answer["turn"], answer["codex_text"]), ("queue", 2, "Reply 2")
            )
            self.assertNotIn(sid, str(b))
            self.assertTrue(self.call({"chat": "typo", "prompt": "No delivery"})["isError"])
            db.execute("update threads set archived=1")
            db.commit()
            self.assertTrue(self.call({"chat": "queue", "prompt": "No delivery"})["isError"])
            self.assertEqual(len(sends), 2)

    def test_linked_chats_need_explicit_opt_in_and_stop_if_changed(self):
        sid, path, _ = self.native_session()
        store = relay.book("codex")
        self.assertEqual(store.summary()["chats"], [])
        store.link(store.prepare({"new_chat": "demo"}), sid)
        with self.assertRaises(relay.Stop):
            store.link(store.prepare({"new_chat": "duplicate"}), sid)
        self.assertEqual(store.prepare({"chat": "demo"})["id"], sid)
        path.write_text("Updated outside relay")
        self.assertEqual(store.summary()["chats"][0]["state"], "changed")
        with patch.object(ask, "query") as send:
            self.assertTrue(self.call({"prompt": "test", "chat": "demo"})["isError"])
            send.assert_not_called()
        del store.rows["demo"]
        store.save()
        self.assertTrue(path.exists())
        self.assertEqual(store.summary()["chats"], [])

    def test_dispatch_locks_both_names_and_checks_binding_before_reply(self):
        first, _, _ = self.native_session()
        second, _, _ = self.native_session()
        store = relay.book("codex")
        for name, sid in (("alpha", first), ("beta", second)):
            store.link(store.prepare({"new_chat": name}), sid)

        def rebind(prompt, *, chat, before_send, chat_dir):
            before_send()
            self.assertEqual(chat["id"], first)
            other = self.call({"chat": "beta", "prompt": "Conflicting request"})
            self.assertTrue(other["isError"])
            with self.assertRaises(relay.Stop):
                relay.chat_cli(
                    type("Opts", (), {"action": "forget", "target": "codex", "name": "alpha"})()
                )
            # Simulate another writer ignoring the lock.
            raw = json.loads(store.path.read_text())
            a, b = raw["codex"]["alpha"], raw["codex"]["beta"]
            a["id"], b["id"] = b["id"], a["id"]
            store.path.write_text(json.dumps(raw))
            return first, "stale reply"

        with patch.object(ask, "query", side_effect=rebind) as query:
            result = self.call({"chat": "alpha", "prompt": "First task"})
        query.assert_called_once()
        self.assertTrue(result["isError"])
        self.assertNotIn("stale reply", str(result))
        self.assertTrue(relay.book("codex").lookup("alpha")["pending"])

    def test_reject_mismatched_or_incomplete_events(self):
        sid = str(uuid.uuid4())
        started = json.dumps({"type": "thread.started", "thread_id": sid}) + "\n"
        turn = json.dumps({"type": "turn.started"}) + "\n"
        message = (
            json.dumps(
                {"type": "item.completed", "item": {"type": "agent_message", "text": "answer"}}
            )
            + "\n"
        )
        complete = json.dumps({"type": "turn.completed"})
        with self.assertRaises(ask.Unavailable):
            ask.chat_result(started + turn + message + complete, str(uuid.uuid4()))
        for data in (
            started + turn + message,
            started + turn + complete,
            started + started + turn + message + complete,
            started + turn + message + complete + "\n" + turn,
            started
            + turn
            + json.dumps({"type": "item.completed", "item": {"type": "command_execution"}})
            + "\n"
            + message
            + complete,
        ):
            with self.assertRaises(ask.Unavailable):
                ask.chat_result(data, sid)

    def test_private_index_and_lock(self):
        path = relay.ROOT / "chats.json"
        path.write_text("not json")
        with self.assertRaises(relay.Stop):
            relay.book("codex")
        path.unlink()
        path.symlink_to(relay.ROOT / "missing")
        with self.assertRaises(relay.Stop):
            relay.book("codex")
        with relay.locked(), patch.object(ask, "query") as send:
            self.assertTrue(self.call({"new_chat": "job", "prompt": "Check"})["isError"])
            send.assert_not_called()

    def test_one_inline_answer(self):
        def fake(args, **opts):
            if "login" in args:
                reply = "Logged in using ChatGPT"
            elif "--help" in args:
                reply = " ".join(ask.FLAGS + ["--disable"])
            elif "features" in args:
                reply = "\n".join(f"{f} false" for f in ask.OFF)
            else:
                self.assertIn('model_reasoning_effort="low"', args)
                self.assertIn("--no-subagents", args)
                self.assertIn("--ephemeral", args)
                self.assertIn("read-only", args)
                self.assertNotIn("Synthetic question", args)
                self.assertEqual(opts["input"], "Synthetic question")
                self.assertEqual((Path(opts["cwd"]) / "task.md").read_text(), ask.INSTRUCTION)
                self.assertIn("project_doc_max_bytes=0", args)
                self.assertIn("skills.include_instructions=false", args)
                if sys.platform == "darwin":
                    self.assertIn(ask.PROFILE, args)
                self.assertEqual(set(opts["env"]), {"HOME", "PATH", "LANG"})
                reply = "Answer " + "x" * 2000
            return subprocess.CompletedProcess(args, 0, reply, "hidden diagnostic")

        with (
            patch.object(ask.sp, "run", side_effect=fake) as run,
            patch.dict(os.environ, {}, clear=True),
        ):
            result = self.call({"prompt": "Synthetic question"})
        self.assertFalse(result["isError"])
        data = json.loads(result["content"][0]["text"])
        self.assertTrue(data["codex_text"].startswith("Answer "))
        self.assertTrue(data["truncated"])
        self.assertEqual(len(data["codex_text"]), relay.MAX_ADVICE)
        self.assertEqual(data["effort_requested"], "low")
        self.assertEqual(sum("input" in c.kwargs for c in run.call_args_list), 1)

    def test_reverse_scope_filters_and_cached_calls(self):
        names = [entry["name"] for entry in relay.dispatch("tools/list", {}, reverse=True)["tools"]]
        self.assertEqual(names, ["ask_codex", "list_chats"])
        with patch.object(ask.sp, "run") as run:
            for args in (
                {},
                {"prompt": "invented", "effort": "max"},
                {"prompt": None},
                *(
                    {"prompt": p}
                    for p in (
                        "",
                        "user@example.invalid",
                        "read /tmp/private",
                        "x " * 801,
                        "token: placeholder",
                    )
                ),
            ):
                self.assertTrue(self.call(args)["isError"])
            self.assertTrue(self.call({"prompt": "hello"}, "review_claude")["isError"])
            with patch.dict(os.environ, CODEX_THREAD_ID="nested"):
                self.assertIn("nested", self.call({"prompt": "hello"})["content"][0]["text"])
            (relay.ROOT / "manual-only").touch()
            self.assertEqual(relay.dispatch("tools/list", {}, reverse=True)["tools"], [])
            self.assertIn("off", self.call({"prompt": "hello"})["content"][0]["text"])
            run.assert_not_called()

    def test_no_retry_or_diagnostics_on_timeout(self):
        with patch.object(
            ask, "query", side_effect=subprocess.TimeoutExpired("sensitive", 1)
        ) as send:
            failure = self.call({"prompt": "one question"})
        send.assert_called_once()
        self.assertTrue(failure["isError"])
        self.assertIn("No retry", str(failure))
        self.assertNotIn("sensitive", str(failure))

    @unittest.skipUnless(sys.platform == "darwin", "macOS worker profile")
    def test_worker_excludes_only_its_own_access_to_global_instructions(self):
        home = relay.ROOT
        cfg = home / ".codex"
        cfg.mkdir()
        files = [
            cfg / "AGENTS.md",
            cfg / "AGENTS.override.md",
            cfg / "skills" / "sample",
            cfg / "memories" / "sample",
            home / ".agents" / "skills" / "sample",
        ]
        for path in files:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("synthetic")
        probe = """import sys, pathlib
for p in sys.argv[1:6]:
    try:
        pathlib.Path(p).read_text()
    except PermissionError:
        continue
    raise SystemExit("global file was visible")
print(pathlib.Path("task.md").read_text())
"""
        with patch.object(Path, "home", return_value=home):
            cmd = ask.worker_command(
                [sys.executable, "-IS", "-B", "-c", probe, *map(str, files), "-"],
                home,
                text_only=True,
            )
        out = subprocess.check_output(cmd, cwd=home, text=True, timeout=10)
        self.assertEqual(out.strip(), ask.INSTRUCTION)
        self.assertTrue(all(path.read_text() == "synthetic" for path in files))


class InstallTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / "home with spaces"
        self.home.mkdir()
        self.runtime = {
            "models": {"opus": "test-opus"},
            "sha256": "no-vendor-executable",
            "claude": str(self.home / "missing-cli"),
            "codex": None,
        }
        self.app = self.home / ".local/share/prompt-relay"
        self.conf = self.home / ".codex/config.toml"
        self.agents = self.home / ".codex/AGENTS.md"

    def install(self, **kw):
        return installer.install(self.home, self.runtime, register=True, agents=True, **kw)

    def test_opt_out_and_skill_discovery(self):
        installer.install(self.home, self.runtime, agents=False, register=False, apply=True)
        self.assertFalse(self.conf.exists())
        self.assertFalse(self.agents.exists())
        self.assertFalse((self.home / ".claude/skills/prompt-relay/SKILL.md").exists())
        self.install(apply=True)
        expected = (installer.SOURCE / "agents/prompt-relay/SKILL.md").read_bytes()
        for folder in (
            self.home / ".agents",
            self.home / ".claude",
            *(self.home / ".config/prompt-relay" / slot for slot in "abc"),
        ):
            skill = folder / "skills/prompt-relay/SKILL.md"
            self.assertEqual(skill.read_bytes(), expected)
            self.assertEqual(skill.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.install(apply=True), [])
        skill.write_text("custom instructions")
        with self.assertRaises(ValueError):
            self.install(apply=True)
        self.assertEqual(skill.read_text(), "custom instructions")

    def test_four_hosts_preserve_existing_instructions_and_skills(self):
        self.runtime["subscriptions"] = {"gemini": {}, "grok": {}}
        paths = (
            self.agents,
            self.home / ".claude/CLAUDE.md",
            self.home / ".grok/AGENTS.md",
            self.home / ".gemini/GEMINI.md",
            self.home / ".grok/skills/existing/SKILL.md",
            self.home / ".gemini/config/rules/team.md",
        )
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"Custom rules\r\n")
        preview = self.install(reverse=False)
        self.assertTrue(all(path.read_bytes() == b"Custom rules\r\n" for path in paths))
        self.assertEqual(preview, self.install(reverse=False, apply=True))
        self.assertFalse(self.install(reverse=False, apply=True))
        for path in paths[:2]:
            self.assertTrue(path.read_bytes().startswith(b"Custom rules\r\n"))
            self.assertEqual(path.read_text().count(installer.BEGIN), 1)
        for path in paths[2:]:
            self.assertEqual(path.read_bytes(), b"Custom rules\r\n")
        for folder in (self.home / ".grok", self.home / ".gemini/config"):
            self.assertIn("prompt-relay consult", (folder / "rules/prompt-relay.md").read_text())
            self.assertTrue((folder / "skills/prompt-relay/SKILL.md").is_file())
        custom = self.home / ".grok/rules/prompt-relay.md"
        custom.write_text("Personal rule")
        with self.assertRaises(ValueError):
            self.install(reverse=False, apply=True)
        self.assertEqual(custom.read_text(), "Personal rule")

    def test_doctor_checks_existing_registration_without_a_prompt(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        self.runtime["subscriptions"] = {"gemini": {}, "grok": {}}
        self.runtime["codex"] = "mock"
        self.install(reverse=False, apply=True)
        ctx = SimpleNamespace(
            home=self.home,
            config=self.runtime,
            status=Mock(return_value={}),
            policy=lambda: {"auto_enabled": True},
            dispatch=Mock(return_value={"tools": [{"name": "ask_grok"}]}),
            codex=Mock(),
            run=Mock(return_value={"next_profile": None}),
            stop=relay.Stop,
        )
        report = module("doctor").report(ctx)
        self.assertFalse(report["live_replies_tested"])
        for host in ("codex", "claude", "grok", "gemini"):
            self.assertTrue(report["hosts"][host]["instructions"])
            self.assertTrue(report["hosts"][host]["skill"])
        self.assertEqual(report["hosts"]["codex"]["configured_tools"], ["ask_grok"])
        self.assertFalse(report["hosts"]["claude"]["registered"])
        ctx.codex.query.assert_called_once_with(None)
        ctx.run.assert_called_once_with("claude_status", {})
        self.assertTrue(all(c.args[0] == "tools/list" for c in ctx.dispatch.call_args_list))

    def test_default_both_directions(self):
        config = self.home / ".claude.json"
        self.runtime["codex"] = "fake-codex"
        config.write_text(json.dumps({"mcpServers": {"other": {"command": "keep"}}}))
        expected = self.home / ".local/bin/prompt-relay"

        def fake_add(cmd, **opts):
            self.assertTrue(expected.is_file())
            self.assertEqual(opts["env"]["HOME"], str(self.home))
            self.assertNotIn("CLAUDE_CONFIG_DIR", opts["env"])
            self.assertEqual(
                cmd,
                [
                    self.runtime["claude"],
                    "mcp",
                    "add",
                    "--scope",
                    "user",
                    "--transport",
                    "stdio",
                    "prompt_relay",
                    "--",
                    str(expected),
                    "serve-codex",
                ],
            )
            data = json.loads(config.read_text())
            data["mcpServers"]["prompt_relay"] = {
                "type": "stdio",
                "command": cmd[-2],
                "args": cmd[-1:],
            }
            config.write_text(json.dumps(data))
            return subprocess.CompletedProcess(cmd, 0)

        with patch.object(installer.subprocess, "run", side_effect=fake_add) as run:
            preview = installer.install(self.home, self.runtime)
            self.assertIn(config, preview)
            self.assertFalse(expected.exists())
            run.assert_not_called()
            self.assertEqual(installer.install(self.home, self.runtime, apply=True), preview)
            self.assertEqual(installer.install(self.home, self.runtime, apply=True), [])
            run.assert_called_once()
        self.assertIn("other", json.loads(config.read_text())["mcpServers"])
        self.assertIn("prompt-relay", self.agents.read_text())
        self.assertIn("prompt-relay", (self.home / ".claude/CLAUDE.md").read_text())
        tools = tomllib.loads(self.conf.read_text())["mcp_servers"]["prompt_relay"]["tools"]
        self.assertTrue(all(tool["approval_mode"] == "prompt" for tool in tools.values()))

    def test_conflict_and_no_reverse(self):
        self.runtime["codex"] = "fake-codex"
        path = self.home / ".claude.json"
        body = '{"mcpServers":{"prompt_relay":{"command":"keep"}}}'
        path.write_text(body)
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            installer.install(self.home, self.runtime, apply=True)
        self.assertFalse(self.conf.exists())
        with patch.object(installer.subprocess, "run") as call:
            installer.install(self.home, self.runtime, reverse=False, apply=True)
            self.assertTrue(self.conf.exists())
            self.assertEqual(path.read_text(), body)
            call.assert_not_called()

    def test_reverse_failure_rolls_back_managed_files(self):
        self.runtime["codex"] = "fake-codex"
        with (
            patch.object(
                installer.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)
            ),
            self.assertRaisesRegex(ValueError, "registration unconfirmed"),
        ):
            installer.install(self.home, self.runtime, apply=True)
        self.assertFalse(self.conf.exists())
        self.assertFalse(self.agents.exists())
        self.assertFalse((self.home / ".agents/skills/prompt-relay/SKILL.md").exists())

    def test_active_override_preserved(self):
        override = self.agents.with_name("AGENTS.override.md")
        override.parent.mkdir()
        override.write_text("Personal rules\n")
        installer.install(self.home, self.runtime, apply=True)
        self.assertTrue(override.read_text().startswith("Personal rules\n"))
        self.assertIn(installer.BEGIN, override.read_text())
        self.assertFalse(self.agents.exists())

    def test_preview_install_repeat_and_real_cli(self):
        self.assertTrue(self.install())
        self.assertEqual(list(self.home.iterdir()), [])
        self.conf.parent.mkdir()
        self.conf.write_text('[other]\nname = "keep"\n')
        self.agents.write_text("Other instructions\n")
        self.install(apply=True)
        self.assertEqual(self.install(apply=True), [])
        self.assertTrue(self.agents.read_text().startswith("Other instructions\n"))
        self.assertEqual(self.agents.read_text().count(installer.BEGIN), 1)
        self.assertEqual(tomllib.loads(self.conf.read_text())["other"]["name"], "keep")
        for slot in "abc":
            p = self.home / ".config/prompt-relay" / slot
            self.assertTrue((p / "CLAUDE.md").exists())
            self.assertIn(
                "Never show a face",
                (p / "skills/cinematic-blender/references/relay.md").read_text(),
            )
        cli = self.home / ".local/bin/prompt-relay"
        self.assertEqual(cli.stat().st_mode & 0o777, 0o700)
        resp = subprocess.check_output(
            [cli, "plan", "blender", "--public"], cwd=self.home, text=True
        )
        self.assertEqual(json.loads(resp)["arguments"]["skill"], "cinematic-blender")
        self.assertNotIn("test-opus", resp)
        # Fresh host, real stdio handshake. Do not query accounts or call a model.
        config = tomllib.loads(self.conf.read_text())["mcp_servers"]["prompt_relay"]
        batch = "".join(
            json.dumps({"jsonrpc": "2.0", "id": i, "method": m, "params": {}}) + "\n"
            for i, m in enumerate(("initialize", "tools/list"))
        )
        out = subprocess.check_output(
            [config["command"], *config["args"]],
            input=batch,
            text=True,
            cwd=config["cwd"],
            timeout=12,
        )
        hello, tools = [json.loads(row)["result"] for row in out.splitlines()]
        self.assertEqual(hello["serverInfo"]["name"], "prompt-relay")
        eligible = {entry["name"]: entry for entry in tools["tools"]}
        self.assertIn("ask_claude", eligible)
        self.assertEqual(
            eligible["ask_claude"]["inputSchema"]["properties"]["model"]["enum"], ["opus"]
        )
        reverse = subprocess.check_output([cli, "serve-codex"], input=batch, text=True, timeout=12)
        hello, tools = [json.loads(row)["result"] for row in reverse.splitlines()]
        self.assertEqual(hello["serverInfo"]["name"], "prompt-relay-codex")
        self.assertNotIn("review_claude", str(tools))

    def test_intermediate_profile_directories_do_not_depend_on_umask(self):
        previous = os.umask(0o022)
        try:
            self.install(apply=True)
            self.assertEqual(self.install(apply=True), [])
        finally:
            os.umask(previous)
        for slot in "abc":
            base = self.home / ".config/prompt-relay" / slot
            for path in (base, base / "skills", base / "skills/cinematic-blender"):
                self.assertEqual(path.stat().st_mode & 0o777, 0o700)

    def test_preserve_existing_config_and_approvals(self):
        self.install(apply=True)
        value = self.conf.read_text().replace(
            'approval_mode = "prompt"', 'approval_mode = "approve"'
        )
        self.conf.write_text(value)
        self.assertFalse(self.install(apply=True))
        self.assertEqual(self.conf.read_text(), value)
        for size in (4, 5):
            self.conf.write_text(
                value.replace(
                    json.dumps(installer.DEFAULT_TOOLS), json.dumps(installer.DEFAULT_TOOLS[:size])
                )
            )
            self.assertEqual(self.install(apply=True), [self.conf])
            self.assertEqual(self.conf.read_text(), value)
        self.conf.write_text('[mcp_servers.prompt_relay]\ncommand = "different"\n')
        with self.assertRaises(ValueError):
            self.install(apply=True, update=True)

    def test_upgrade_five_tool_installation(self):
        self.install(apply=True)
        old = self.conf.read_text().split("[mcp_servers.prompt_relay.tools.ask_gemini]")[0]
        old = old.replace(
            json.dumps(installer.DEFAULT_TOOLS), json.dumps(installer.DEFAULT_TOOLS[:5])
        )
        old = old.replace('approval_mode = "prompt"', 'approval_mode = "approve"')
        self.conf.write_text(old)
        self.assertEqual(self.install(apply=True), [self.conf])
        server = tomllib.loads(self.conf.read_text())["mcp_servers"]["prompt_relay"]
        self.assertEqual(server["enabled_tools"], installer.DEFAULT_TOOLS)
        self.assertEqual(server["tools"]["ask_claude"]["approval_mode"], "approve")
        for tool in ("ask_gemini", "ask_grok"):
            self.assertEqual(server["tools"][tool]["approval_mode"], "prompt")
        self.assertFalse(self.install(apply=True))

    def test_symlinks_and_modified_files_are_preserved(self):
        self.install(apply=True)
        p = self.app / "relay.py"
        p.write_text("my edits")
        with self.assertRaises(ValueError):
            self.install(apply=True)
        self.assertEqual(p.read_text(), "my edits")
        p.unlink()
        p.symlink_to(self.conf)
        with self.assertRaises(ValueError):
            self.install(update=True, apply=True)

    def test_rollback(self):
        actual = installer.atomic

        def fail(path, data, mode):
            if path.name == "plan.py":
                raise OSError("synthetic disk error")
            actual(path, data, mode)

        with patch.object(installer, "atomic", side_effect=fail), self.assertRaises(OSError):
            self.install(apply=True)
        self.assertFalse((self.app / "motion.py").exists())
        self.assertFalse(self.conf.exists())

    def test_compatibility_probe(self):
        exe = self.home / "fixture"
        exe.write_text("#!/bin/sh\nprintf '%s\\n' '--tools'\n")
        exe.chmod(0o700)
        with self.assertRaisesRegex(ValueError, "Incompatible"):
            installer.check_claude(exe)
        exe.write_text(
            "#!/bin/sh\necho '--tools --restricted --safe-mode --strict-mcp-config --permission-prompts --disable-slash-commands --no-chrome --no-session-persistence'\n"
        )
        self.assertEqual(installer.check_claude(exe), hashlib.sha256(exe.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main(verbosity=2)
