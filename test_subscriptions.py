"""Exercise both servers and native CLI contracts without real accounts or network."""

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


relay = load("relay")
plan = load("plan")
native = relay.subscriptions
MODEL = "gemini-example-high"
PROMPT = "Which of the two imaginary calendars skips a day?"


class SubscriptionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.config = {}
        for provider, name in native.CLIENTS.items():
            binary = base / name
            binary.write_bytes(b"fixture")
            self.config[provider] = {
                "path": str(binary),
                "sha256": hashlib.sha256(b"fixture").hexdigest(),
            }
        self.config["gemini"]["model"] = MODEL
        self.enterContext(
            patch.multiple(relay, ROOT=base / "root", APP=base / "app", NATIVE=self.config)
        )
        relay.directories()
        self.sent = []
        self.login = True
        self.hooks = []
        self.timeout = False
        self.events = [
            {"event": "init", "init": {"model": MODEL}},
            {"event": "step_update", "step_update": {"step_type": "agent_response"}},
            {
                "event": "result",
                "result": {"status": "SUCCESS", "num_turns": 1, "response": "A day."},
            },
        ]
        self.execute = self.enterContext(patch.object(native, "execute", side_effect=self.client))

    def client(self, cmd, cwd, data=b"", **kw):
        self.assertEqual(list(Path(cwd).iterdir()), [])
        self.assertNotIn(PROMPT, " ".join(map(str, cmd)))
        if "whoami" in cmd:
            return json.dumps({"isAuthenticated": self.login, "hasRefreshToken": self.login})
        if "inspect" in cmd:
            return json.dumps(
                {
                    "loginPolicy": {"authProviderCommand": None},
                    "hooks": self.hooks,
                    "mcpServers": [],
                    "plugins": [],
                    "projectInstructions": [],
                }
            )
        if "login" in cmd:
            return "Signed in as example" if self.login else "Not signed in"
        if "usage" in cmd:
            return '{"status":"SUCCESS","command":{"name":"usage"}}'
        if "models" in cmd:
            return MODEL
        self.sent.append(cmd[0].name)
        if self.timeout:
            raise subprocess.TimeoutExpired("sensitive diagnostic", 1)
        if "--prompt-file" in cmd:
            self.source = Path(cmd[-1])
            self.assertEqual(self.source.stat().st_mode & 0o077, 0)
            self.assertEqual(self.source.read_text(), PROMPT)
            self.assertEqual(cmd[cmd.index("--tools") + 1], "")
            self.assertIn("--no-subagents", cmd)
            self.assertIn("--no-memory", cmd)
            return "A day."
        self.assertEqual(len(data.splitlines()), 1)
        self.assertTrue(json.loads(data)["message"]["content"].endswith(PROMPT))
        settings = json.loads(cmd[cmd.index("--settings") + 1])
        self.assertIn("command(*)", settings["permissions"]["deny"])
        self.assertIn("mcp(*)", settings["permissions"]["deny"])
        self.assertIn("--disable-slash-commands", cmd)
        return "\n".join(map(json.dumps, self.events))

    def call(self, name, reverse=False, **args):
        return relay.dispatch(
            "tools/call", {"name": name, "arguments": {"prompt": PROMPT, **args}}, reverse=reverse
        )

    def test_both_hosts_inline_answer(self):
        for reverse in (False, True):
            names = {t["name"] for t in relay.dispatch("tools/list", {}, reverse=reverse)["tools"]}
            for name in ("ask_gemini", "ask_grok"):
                self.assertIn(name, names)
                response = self.call(name, reverse)
                self.assertFalse(response["isError"], response)
                self.assertEqual(json.loads(response["content"][0]["text"])["answer"], "A day.")
            self.assertFalse(self.source.exists())
        self.assertEqual(self.sent, ["agy", "grok"] * 2)

    def test_off_and_invalid_input_stop_before_launch(self):
        for name in ("ask_gemini", "ask_grok"):
            for args in (
                {"chat": "x"},
                {"model": "other"},
                {"prompt": "Bearer " + "x" * 36},
                {"prompt": " "},
                {"prompt": "x" * 24001},
            ):
                self.assertTrue(self.call(name, **args)["isError"])
        (relay.ROOT / "manual-only").touch()
        for reverse in (False, True):
            names = {t["name"] for t in relay.dispatch("tools/list", {}, reverse=reverse)["tools"]}
            for name in ("ask_gemini", "ask_grok"):
                self.assertNotIn(name, names)
                self.assertTrue(self.call(name, reverse)["isError"])
        self.execute.assert_not_called()

    def test_login_and_status_no_sends(self):
        self.assertNotIn("example@", str(native.status(self.config)))
        self.login = False
        for provider in self.config:
            self.assertTrue(self.call("ask_" + provider)["isError"])
        self.assertFalse(self.sent)

    def test_custom_hooks_and_changed_binary_stop(self):
        self.hooks = ["custom"]
        self.assertTrue(self.call("ask_grok")["isError"])
        self.config["gemini"]["sha256"] = "changed"
        self.assertTrue(self.call("ask_gemini")["isError"])
        self.assertFalse(self.sent)

    def test_no_retry_or_diagnostic_leak(self):
        self.timeout = True
        for name in ("ask_gemini", "ask_grok"):
            reply = self.call(name)
            self.assertTrue(reply["isError"])
            self.assertNotIn("sensitive diagnostic", str(reply))
        self.assertEqual(self.sent, ["agy", "grok"])

    def test_mismatch_tools_missing_result(self):
        self.events[0]["init"]["model"] = "other"
        self.assertTrue(self.call("ask_gemini")["isError"])
        self.events[0]["init"]["model"] = MODEL
        self.events[1]["step_update"]["step_type"] = "tool"
        self.assertTrue(self.call("ask_gemini")["isError"])
        self.events.pop()
        self.assertTrue(self.call("ask_gemini")["isError"])

    def test_no_inherited_environment(self):
        with patch.object(subprocess, "Popen") as start:
            proc = start.return_value.__enter__.return_value
            proc.communicate.return_value = (b"ok", None)
            proc.returncode = 0
            load("subscriptions").execute([sys.executable], relay.ROOT)
            self.assertEqual(set(start.call_args.kwargs["env"]), {"HOME", "PATH", "LANG"})

    def test_native_scope(self):
        text = "Invented contact alex@example.test in a meeting transcript"
        for name in ("ask_gemini", "ask_grok"):
            with patch.object(native, "request", return_value={"answer": "example"}) as request:
                reply = self.call(name, prompt=text)
                if hasattr(relay, "text_policy"):
                    self.assertFalse(reply["isError"])
                    request.assert_called_once_with(name[4:], self.config, text)
                else:
                    self.assertTrue(reply["isError"])
                    request.assert_not_called()

    def test_command_hosts_and_all_destinations(self):
        with (
            patch.dict(relay.CONFIG, {"codex": "fixture"}),
            patch.object(relay, "reverse_call") as codex,
            patch.object(relay, "run") as claude,
        ):
            for origin, target in (("gemini", "grok"), ("grok", "gemini")):
                self.assertEqual(relay.consult(origin, target, PROMPT)["answer"], "A day.")
                relay.consult(origin, "codex", PROMPT)
                codex.assert_called_with("ask_codex", {"prompt": PROMPT})
                relay.consult(origin, "claude", PROMPT)
                claude.assert_called_with("review_claude", {"prompt": PROMPT, "model": "opus"})
                with self.assertRaises(relay.Stop):
                    relay.consult(origin, origin, PROMPT)
                with self.assertRaises(relay.Stop):
                    relay.consult(origin, target, "x" * 1601)
            (relay.ROOT / "manual-only").touch()
            with self.assertRaises(relay.Stop):
                relay.consult("gemini", "codex", PROMPT)
            self.assertEqual(codex.call_count, 2)
            self.assertEqual(claude.call_count, 2)
            self.assertEqual(self.sent, ["grok", "agy"])

    def test_command_host_plans(self):
        for origin, task, target in (
            ("gemini", "challenge", "grok"),
            ("grok", "reconcile", "gemini"),
            ("gemini", "code", "codex"),
            ("grok", "decision", "claude"),
        ):
            options = {"origin": origin, "providers": ("gemini", "grok", "codex"), "public": True}
            self.assertEqual(
                plan.plan(task, **options)["action"], f"consult --from {origin} {target}"
            )
            for flags in (
                {"auto": False},
                {"nested": True},
                {"local_only": True},
                {"decisive_test": True},
                {"public": False},
                {"providers": ()},
            ):
                self.assertEqual(plan.plan(task, **(options | flags))["action"], "local")
        self.assertEqual(
            plan.plan("challenge", origin="grok", providers=("grok",), public=True)["action"],
            "local",
        )

    def test_planner(self):
        for task, provider in (("challenge", "grok"), ("reconcile", "gemini")):
            for origin in ("codex", "claude"):
                options = {"public": True, "providers": (provider,), "origin": origin}
                self.assertEqual(plan.plan(task, **options)["action"], "ask_" + provider)
                for overrides in (
                    {"providers": ()},
                    {"public": False},
                    {"nested": True},
                    {"auto": False},
                    {"decisive_test": True},
                ):
                    self.assertEqual(plan.plan(task, **(options | overrides))["action"], "local")


if __name__ == "__main__":
    unittest.main()
