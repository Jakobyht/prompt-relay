"""Local installation and routing tests. No vendor binary or subscription required."""

import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import tomllib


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
        m = patch.multiple(relay, ROOT=base / "config", APP=base / "app")
        m.start()
        self.addCleanup(m.stop)
        relay.directories()
        module_patch = patch.object(relay, "local_module", return_value=ask)
        module_patch.start()
        self.addCleanup(module_patch.stop)

    def call(self, args, name="ask_codex"):
        return relay.dispatch("tools/call", {"name": name, "arguments": args}, reverse=True)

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
        self.assertEqual(names, ["ask_codex"])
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
        self.conf.write_text('[mcp_servers.prompt_relay]\ncommand = "different"\n')
        with self.assertRaises(ValueError):
            self.install(apply=True, update=True)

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

        with patch.object(installer, "atomic", side_effect=fail):
            with self.assertRaises(OSError):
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
