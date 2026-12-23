"""Offline behavior checks. Uses only synthetic profiles in a temporary directory."""

import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("relay", Path(__file__).with_name("relay.py"))
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)

FAKE = r"""
import json, os, sys, time
from pathlib import Path
cfg = Path(os.environ["CLAUDE_CONFIG_DIR"])
assert Path.cwd() == cfg.parent/"empty"
assert "RELAY_TEST_VARIABLE" not in os.environ
if sys.argv[1:] == ["auth","status","--json"]:
    print((cfg/"synthetic.json").read_text())
    sys.exit(0)
assert sys.argv[1]=="--print" and sys.argv[sys.argv.index("--tools")+1] == ""
system = sys.argv[sys.argv.index("--system-prompt")+1]
assert "Codex" in system and "Never delegate." in system
assert sys.argv[sys.argv.index("--max-turns")+1]=="1"
assert str(cfg) not in system and "ask-astra" not in system
assert {"--strict-mcp-config","--safe-mode","--restricted","--disable-slash-commands","--no-chrome"} <= set(sys.argv)
msg=json.loads(sys.stdin.buffer.read())["message"]["content"][0]["text"]
assert msg not in sys.argv
session=None
if "--session-id" in sys.argv or "--resume" in sys.argv:
    assert "--no-session-persistence" not in sys.argv and "--continue" not in sys.argv
    directory=cfg/"projects"/"fake"
    directory.mkdir(parents=True,exist_ok=True)
    if "--resume" in sys.argv:
        path=Path(sys.argv[sys.argv.index("--resume")+1])
        assert path.parent==directory and path.is_file()
    else:
        path=directory/(sys.argv[sys.argv.index("--session-id")+1]+".jsonl")
        assert not path.exists()
    session=path.stem
    with path.open("a") as out:out.write(msg+"\n")
    if msg=="mismatched-id":session="other"
    msg=path.read_text().strip()
else:
    assert "--no-session-persistence" in sys.argv
if (cfg.parent/"inspect-synthetic").exists():
    (cfg.parent/"received-system").write_text(system)
with (cfg.parent/"calls").open("a") as f: f.write(cfg.name)
def event(**kw): print(json.dumps(dict(session_id=session,**kw)),flush=True)
model=sys.argv[sys.argv.index("--model")+1]
effort=sys.argv[sys.argv.index("--effort")+1]
assert model in ("test-opus","test-fable")
assert effort in ("low","medium","high","xhigh","max") and "--fallback-model" not in sys.argv
assert os.getenv("CLAUDE_CODE_MAX_RETRIES") == "0"
if msg=="check review": assert "100 words" in sys.argv[sys.argv.index("--system-prompt")+1]
event(type="system",subtype="init",model=model if msg!="bad init" else "other",tools=[],mcp_servers=[],apiKeySource="none")
if msg == "wait now":
    time.sleep(20)
if msg == "error now":
    print("diagnostic text",file=sys.stderr)
    event(type="result",subtype="success",is_error=True,result="internal diagnostic")
    sys.exit(1)
if msg == "reject now":
    event(type="rate_limit_event",rate_limit_info={"status":"rejected","resetsAt":int(time.time())+600})
    sys.exit(1)
event(type="rate_limit_event",rate_limit_info={"status":"allowed_warning","utilization":0.84,
     "rateLimitType":"five_hour","resetsAt":int(time.time())+7200,"overageEnabled":msg=="credits on"})
if msg!="missing model":
    event(type="assistant",message={"model":model if msg!="bad model" else "other"})
event(type="result",subtype="success",is_error=False,result=msg if msg!="long" else "a"*3100,
      modelUsage={model if msg!="bad usage" else "other":{}},effort="max" if msg=="mismatch" else None if msg=="unknown" else effort)
"""


class RelayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        app, root = base / "install", base / "config"
        app.mkdir(mode=0o700)
        fake = app / "claude"
        fake.write_text("#!" + sys.executable + " -IS\n" + FAKE)
        fake.chmod(0o700)
        m = patch.multiple(
            r,
            APP=app,
            ROOT=root,
            CLAUDE=fake,
            MODELS={"opus": "test-opus", "fable": "test-fable"},
            FOCUS={
                "assist": "opus",
                "design": "opus",
                "logic": "opus",
                "hard_proof": "fable",
                "hard_algorithm": "fable",
            },
            PIN=hashlib.sha256(fake.read_bytes()).hexdigest(),
        )
        m.start()
        self.addCleanup(m.stop)
        r.prepare()
        self.data = {}
        for slot in r.SLOTS:
            self.identity(slot)
            synthetic = ("prompt-relay/v1:" + slot + "@example.invalid").encode()
            self.data[slot] = {"id": hashlib.sha256(synthetic).hexdigest()}
        r.save(self.data)
        self.calls = root / "calls"

    def identity(self, k, **updates):
        info = dict(
            loggedIn=True,
            authMethod="claude.ai",
            apiProvider="firstParty",
            email=k + "@example.invalid",
            subscriptionType="max",
            configDirectory=str(r.ROOT / k),
        )
        (r.ROOT / k / "synthetic.json").write_text(json.dumps({**info, **updates}))

    def test_saved_chat_returns_only_matching_context(self):
        first = r.run(
            "review_claude",
            {"new_chat": "lamp", "context": "Light direction", "prompt": "First observation"},
        )
        self.assertEqual(
            (first["chat"], first["turn"], first["effort_requested"]), ("lamp", 1, "low")
        )
        self.assertIn("Light direction", first["claude_text"])
        self.assertNotIn("First observation", (r.ROOT / "chats.json").read_text())
        self.assertEqual((r.ROOT / "chats.json").stat().st_mode & 0o777, 0o600)
        # A different profile would win automatic selection now.
        data = r.state()
        data["b"]["last"] = time.time() + 500
        data["b"]["windows"] = dict(data["a"].get("windows", {}))
        r.save(data)
        first2 = r.run("review_claude", {"chat": "lamp", "prompt": "Second observation"})
        self.assertEqual((first2["turn"], first2["profile"]), (2, first["profile"]))
        self.assertIn("First observation", first2["claude_text"])
        isolated = r.run("review_claude", {"new_chat": "plant", "prompt": "Independent"})
        self.assertEqual(isolated["claude_text"], "Independent")
        listing = r.dispatch("tools/call", {"name": "list_chats"})
        self.assertIn("Light direction", str(listing))
        self.assertNotIn("observation", str(listing))
        self.assertNotIn(
            "lamp", str(r.dispatch("tools/call", {"name": "list_chats"}, reverse=True))
        )
        self.assertEqual(r.run("review_claude", {"prompt": "One off"})["claude_text"], "One off")

    def test_no_fallback_to_another_chat_or_profile(self):
        r.run("review_claude", {"new_chat": "one", "prompt": "First"})
        for fields in (
            {"new_chat": "one"},
            {"chat": "two"},
            {"chat": "one", "new_chat": "two"},
            {"chat": "one", "context": "switch"},
            {"new_chat": "bad/path"},
            {"context": "missing"},
            {"new_chat": "two", "context": "url https://example.org"},
            {"new_chat": "two", "model": "fable"},
            {"new_chat": "two", "context": "line\nbreak"},
        ):
            with self.assertRaises(r.Stop):
                r.run("review_claude", {"prompt": "Check", **fields})
        data = r.state()
        data["a"]["id"] = data["b"]["id"]
        r.save(data)
        with self.assertRaisesRegex(r.Stop, "original Claude profile"):
            r.run("review_claude", {"chat": "one", "prompt": "Check"})
        self.assertEqual(self.calls.read_text(), "a")

    def test_uncertain_session_never_replays(self):
        with self.assertRaisesRegex(r.Stop, "unknown chat"):
            r.run("review_claude", {"new_chat": "bad", "prompt": "mismatched-id"})
        with self.assertRaisesRegex(r.Stop, "uncertain"):
            r.run("review_claude", {"chat": "bad", "prompt": "Check"})
        self.assertEqual(self.calls.read_text(), "a")
        self.assertEqual(r.book("claude").summary()["chats"][0]["state"], "pending")

    def test_saved_production_can_receive_followup(self):
        self.build_context()
        result = r.run(
            "create_with_claude", {"kind": "code", "prompt": "return 1", "new_chat": "counter"}
        )
        self.assertEqual((result["chat"], result["turn"]), ("counter", 1))
        later = r.run("review_claude", {"prompt": "test", "chat": "counter"})
        self.assertIn("return 1", later["claude_text"])

    def test_codex_context_for_each_profile(self):
        for slot in r.SLOTS:
            answer = r.run("ask_claude", {"prompt": "One synthetic check", "profile": slot})
            self.assertEqual(
                (answer["profile"], answer["claude_text"]), (slot, "One synthetic check")
            )
        self.assertEqual(self.calls.read_text(), "abc")

    def install_guidance(self):
        notes = Path(__file__).with_name("relay.md").read_bytes()
        for slot in r.SLOTS:
            target = r.ROOT / slot / "skills/cinematic-blender/references/relay.md"
            target.parent.mkdir(parents=True)
            target.write_bytes(notes)
            target.chmod(0o600)
        (r.ROOT / "inspect-synthetic").touch()
        return r.ROOT / "received-system"

    def test_technical_modules_in_actual_worker_input(self):
        system = self.install_guidance()
        for slot in r.SLOTS:
            q = "Block the camera and sew a coat in Blender with rim lighting"
            out = r.run("ask_claude", {"prompt": q, "profile": slot})
            self.assertEqual(out["claude_text"], q)
            self.assertEqual(out["skill"], "cinematic-blender")
            self.assertEqual(out["skill_sections"], ["core", "camera", "tailoring", "lighting"])
            body = system.read_text()
            for term in ("Never show a face", "use_sewing_springs", "1.8 pixels", "strip light"):
                self.assertIn(term, body)
            for term in ("radial silhouette error", "120 degrees", "/Users/", "http", "relay.md"):
                self.assertNotIn(term, body)
        self.assertEqual(self.calls.read_text(), "abc")

    def test_skill_routing_and_opt_out(self):
        system = self.install_guidance()
        for q in (
            "Explain a logic switch.",
            "Use a blender for a smoothie",
            "Review a camera manual",
            "Convert a 3D array to a list",
            "Only classify the cases. A cinematic 3D scene plan. A public essay.",
            "Route these tasks. A Blender coat and a lighting test.",
        ):
            self.assertNotIn("skill", r.run("ask_claude", {"prompt": q}))
            self.assertEqual(system.read_text(), r.ARGS[-1])
        self.assertIn("props", r.blender_sections("Make a 3D lantern", "auto"))
        self.assertIn(
            "tailoring",
            r.blender_sections("Only classify these Blender coats", "cinematic-blender"),
        )
        res = r.run("ask_claude", {"prompt": "Blender coat", "skill": "none"})
        self.assertNotIn("skill", res)
        self.assertNotIn("Never show a face", system.read_text())
        res = r.run("ask_claude", {"prompt": "Turn a brass prop", "skill": "cinematic-blender"})
        self.assertEqual(res["skill_sections"], ["core", "props", "lighting"])
        self.assertIn("radial silhouette error", system.read_text())
        self.assertEqual(
            r.blender_sections("3D-Szene mit Mantel und Licht", "auto"),
            ("core", "tailoring", "lighting"),
        )

    def test_review_creation_and_mcp(self):
        system = self.install_guidance()
        self.build_context()
        for tool in r.dispatch("tools/list", {})["tools"]:
            if tool["name"] not in ("claude_status", "list_chats"):
                self.assertEqual(tool["inputSchema"]["properties"]["skill"]["enum"], list(r.SKILLS))
        out = r.run("review_claude", {"prompt": "Check a Blender head turn", "focus": "design"})
        self.assertEqual(out["skill_sections"], ["core", "checks"])
        self.assertIn("120 degrees", system.read_text())
        self.assertIn("100 words", system.read_text())
        rep = r.dispatch(
            "tools/call",
            {
                "name": "create_with_claude",
                "arguments": {"kind": "data", "prompt": '{"task":"3D prop geometry"}'},
            },
        )
        self.assertFalse(rep["isError"])
        result = json.loads(rep["content"][0]["text"])
        self.assertEqual(result["skill_sections"], ["core", "props"])
        self.assertIn("Return exactly one valid JSON", system.read_text())
        self.assertIn("radial silhouette error", system.read_text())
        self.assertEqual(json.loads(Path(result["file"]).read_text()), {"task": "3D prop geometry"})

    def test_only_approved_notes_and_no_fallback(self):
        self.install_guidance()
        for invalid in ("../../x", "/cinematic-blender", "", None, []):
            with self.assertRaises(r.Stop):
                r.run("ask_claude", {"prompt": "A prop", "skill": invalid})
        p = r.ROOT / "b/skills/cinematic-blender/references/relay.md"
        p.write_text("changed")
        for attempt in range(3):
            with self.assertRaisesRegex(r.Stop, "No prompt sent"):
                r.run("ask_claude", {"prompt": "Tailor a Blender garment", "profile": "b"})
            p.unlink(missing_ok=True)
            if attempt == 1:
                p.symlink_to(r.ROOT / "a/skills/cinematic-blender/references/relay.md")
        self.assertFalse(self.calls.exists())

    def test_auto_and_explicit(self):
        for slot, pct in zip(r.SLOTS, (20, 78, 43)):
            r.manual_usage(self.data[slot], pct)
        r.save(self.data)
        self.assertEqual(r.run("claude_status", {})["next_profile"], "b")
        self.assertFalse(self.calls.exists())
        for requested, expect in (("auto", "b"), ("c", "c")):
            result = r.run("ask_claude", {"prompt": "Test question", "profile": requested})
            self.assertEqual((result["profile"], result["claude_text"]), (expect, "Test question"))
        self.assertEqual(self.calls.read_text(), "bc")
        self.assertEqual(r.state()["b"]["windows"]["five_hour"]["used"], 84)
        self.assertNotIn("Test question", (r.ROOT / "routing.json").read_text())

    def test_stale_and_reset(self):
        now = int(time.time())
        for key, pct in zip(r.SLOTS, (95, 91, 5)):
            r.manual_usage(self.data[key], pct)
        self.data["a"]["windows"]["five_hour"]["at"] = now - 4000
        self.data["b"]["windows"]["five_hour"]["reset"] = now - 1
        view = r.snapshot(self.data, r.accounts(self.data))
        self.assertEqual(view["next_profile"], "c")
        self.assertIsNone(view["profiles"]["a"]["highest_recent_used_pct"])

    def test_ties_and_unknown(self):
        self.assertEqual(r.run("claude_status", {})["next_profile"], "a")
        self.data["b"]["last"] = time.time()
        self.assertEqual(r.snapshot(self.data, r.accounts(self.data))["next_profile"], "b")

    def test_provider_rejection_never_replays(self):
        with self.assertRaisesRegex(r.Stop, "limit"):
            r.run("ask_claude", {"prompt": "reject now"})
        self.assertEqual(self.calls.read_text(), "a")
        self.assertEqual(r.run("claude_status", {})["next_profile"], "b")
        with self.assertRaisesRegex(r.Stop, "No eligible"):
            r.run("ask_claude", {"prompt": "another question", "profile": "a"})
        self.assertEqual(self.calls.read_text(), "a")
        data = r.state()
        data["a"]["blocked"] = int(time.time()) - 1
        self.assertEqual(r.snapshot(data, r.accounts(self.data), "a")["next_profile"], "a")

    def test_credits_pause(self):
        with self.assertRaisesRegex(r.Stop, "credits"):
            r.run("ask_claude", {"prompt": "credits on", "profile": "b"})
        self.assertTrue(r.state()["b"]["credits"])
        self.assertEqual(self.calls.read_text(), "b")

    def test_three_exhausted(self):
        for slot in r.SLOTS:
            r.manual_usage(self.data[slot], 100)
        r.save(self.data)
        with self.assertRaisesRegex(r.Stop, "No eligible"):
            r.run("ask_claude", {"prompt": "No delivery"})
        self.assertFalse(self.calls.exists())

    def test_no_hidden_fallback(self):
        self.identity("a", authMethod="api_key")
        self.identity("b", email="a@example.invalid")
        self.identity("c", loggedIn=False)
        status = r.run("claude_status", {})
        self.assertIsNone(status["next_profile"])
        self.assertNotIn("example.invalid", json.dumps(status))
        self.assertNotIn(self.data["a"]["id"], json.dumps(status))
        self.assertFalse(self.calls.exists())

    def test_duplicate_identity(self):
        self.identity("c", email="a@example.invalid")
        self.data["c"]["id"] = self.data["a"]["id"]
        self.assertEqual(
            r.snapshot(self.data, r.accounts(self.data))["profiles"]["c"]["status"],
            "duplicate account",
        )

    def test_profile_directory(self):
        self.identity("b", configDirectory=str(r.ROOT / "a"))
        self.assertNotIn("id", r.auth("b"))

    def test_diagnostics_stay_local(self):
        reply = r.dispatch(
            "tools/call", {"name": "ask_claude", "arguments": {"prompt": "error now"}}
        )
        self.assertTrue(reply["isError"])
        self.assertNotIn("diagnostic", json.dumps(reply))
        self.assertEqual(self.calls.read_text(), "a")

    def test_plain_text_roundtrip(self):
        with patch.dict(os.environ, RELAY_TEST_VARIABLE="not forwarded"):
            msg = 'Line one\nUnicode Äü ☀ and quotes "here" ' + "ß" * 23900
            result = r.run("ask_claude", {"prompt": msg})
            self.assertEqual(result["claude_text"], msg)

    def test_input_contract(self):
        for args in (
            {"prompt": " "},
            {"prompt": "trial", "file": "a"},
            {"prompt": "trial", "profile": "d"},
            {"prompt": "@notes"},
            {"prompt": "/control"},
            {"prompt": "a" * 24001},
            {"prompt": 123},
        ):
            with self.assertRaises(r.Stop):
                r.run("ask_claude", args)
        self.assertFalse(self.calls.exists())

    def test_single_request(self):
        with r.locked():
            with self.assertRaisesRegex(r.Stop, "in progress"):
                r.run("ask_claude", {"prompt": "simultaneous question"})
        self.assertFalse(self.calls.exists())

    def test_deadline(self):
        start = time.monotonic()
        with self.assertRaisesRegex(r.Stop, "timed out"):
            list(r.stream("c", "wait now", deadline=0.25))
        self.assertLess(time.monotonic() - start, 3)

    def test_only_declared_tools(self):
        self.assertEqual(
            [x["name"] for x in r.dispatch("tools/list", {})["tools"]],
            ["claude_status", "create_with_claude", "review_claude", "ask_claude", "list_chats"],
        )
        self.assertTrue(r.dispatch("tools/call", {"name": "setup", "arguments": {}})["isError"])

    def test_auto_routing(self):
        response = r.dispatch(
            "tools/call", {"name": "review_claude", "arguments": {"prompt": "check review"}}
        )
        self.assertFalse(response["isError"])
        answer = json.loads(response["content"][0]["text"])
        self.assertEqual(
            (answer["claude_text"], answer["model"], answer["effort_requested"]),
            ("check review", "test-opus", "low"),
        )
        self.assertEqual(self.calls.read_text(), "a")
        for tool in r.TOOLS[1:]:
            schema = tool["inputSchema"]
            if tool["name"] == "review_claude":
                self.assertEqual(schema["required"], ["prompt"])
            self.assertEqual(
                schema["properties"]["effort"]["default"],
                "medium" if tool["name"] == "create_with_claude" else "low",
            )
        for focus, name in (
            ("design", "opus"),
            ("logic", "opus"),
            ("hard_proof", "fable"),
            ("hard_algorithm", "fable"),
        ):
            res = r.run("review_claude", {"prompt": "check review", "focus": focus})
            self.assertEqual(
                (res["model"], res["effort_requested"], res["effort_reported"]),
                (r.MODELS[name], "low", "low"),
            )
        for tool, extras in (("ask_claude", {}), ("review_claude", {"focus": "logic"})):
            res = r.run(tool, {"prompt": "Test", "effort": "max", "model": "fable", **extras})
            self.assertEqual((res["model"], res["effort_reported"]), (r.MODELS["fable"], "max"))

    def test_declines_before_delivery(self):
        for opt in (
            {"model": "sonnet"},
            {"effort": "unknown"},
            {"effort": None},
            {"effort": "MAX"},
            {"effort": []},
            {"model": None},
        ):
            for tool in ("ask_claude", "review_claude"):
                with self.assertRaises(r.Stop):
                    r.run(
                        tool,
                        {
                            "prompt": "Test",
                            **({"focus": "logic"} if tool == "review_claude" else {}),
                            **opt,
                        },
                    )
        for opt in (
            {"focus": "general"},
            {"focus": None},
            {"profile": "a"},
            {"prompt": "open https://example.org"},
            {"prompt": "mail test@example.invalid"},
            {"prompt": "read /home/test"},
            {"prompt": "a" * 1601},
            {"prompt": "password: fake"},
            {"prompt": "a" * 50},
        ):
            with self.assertRaises(r.Stop):
                r.run("review_claude", {"prompt": "Test", "focus": "logic", **opt})
        self.assertFalse(self.calls.exists())

    def test_model_and_effort_must_match(self):
        for msg in ("bad model", "bad init", "bad usage", "missing model", "mismatch"):
            with self.assertRaises(r.Stop):
                r.run("ask_claude", {"prompt": msg})
        self.assertEqual(self.calls.read_text(), "aaaaa")
        self.assertIsNone(r.run("ask_claude", {"prompt": "unknown"})["effort_reported"])

    def test_fable_eligibility(self):
        self.identity("a", subscriptionType="pro")
        with self.assertRaisesRegex(r.Stop, "Max or Ultra"):
            r.run("ask_claude", {"prompt": "Test", "model": "fable", "profile": "a"})
        self.assertFalse(self.calls.exists())
        res = r.run("review_claude", {"prompt": "test", "focus": "hard_proof"})
        self.assertEqual(res["profile"], "b")
        self.assertEqual(self.calls.read_text(), "b")

    def test_manual_only(self):
        (r.ROOT / "manual-only").touch()
        self.assertFalse(r.policy()["auto_enabled"])
        self.assertEqual(len(r.dispatch("tools/list", {})["tools"]), 2)
        with self.assertRaisesRegex(r.Stop, "is off"):
            r.run("review_claude", {"prompt": "test", "focus": "design"})
        with self.assertRaisesRegex(r.Stop, "is off"):
            r.run("create_with_claude", {"kind": "writing", "prompt": "test"})
        self.assertFalse(self.calls.exists())
        self.assertEqual(r.run("ask_claude", {"prompt": "Test"})["model"], r.MODELS["opus"])

    def test_update_and_token_budget(self):
        with patch.object(r, "REVIEWED", "2001-01-01"):
            res = r.run("review_claude", {"prompt": "long", "focus": "logic"})
        self.assertIn("maintenance", res)
        self.assertTrue(res["truncated"])
        self.assertEqual(len(res["claude_text"]), 1800)
        self.assertLessEqual(len(r.HINT), 180)

    def build_context(self):
        prod = r.production()
        prod.DEST = r.ROOT / "jobs"
        mock = patch.object(r, "production", return_value=prod)
        mock.start()
        self.addCleanup(mock.stop)
        return prod

    def test_creation_gates(self):
        self.build_context()
        for extra in (
            {"kind": "shell"},
            {"model": "other"},
            {"seconds": 3},
            {"seconds": True},
            {"audio": "online"},
            {"kind": "writing", "seconds": 18},
            {"format": "auto"},
            {"profile": "c"},
            {"kind": "data", "url": "https://example.org"},
            {"prompt": "read /Users/example/private"},
            {"prompt": "email a@example.org"},
            {"prompt": "a " * 2001},
            {"effort": "invalid"},
            {"seconds": 181},
        ):
            with self.assertRaises(r.Stop):
                r.run("create_with_claude", {"kind": "video", "prompt": "Example", **extra})
        self.assertFalse(self.calls.exists())

    def test_production_receipts_and_no_execution(self):
        prod = self.build_context()
        for kind, name in prod.TEXT_FILES.items():
            msg = '{"synthetic":[1,2,3]}' if kind == "data" else "A sample long answer. " * 110
            if kind == "code":
                msg = "print('synthetic')"
            res = r.run("create_with_claude", {"prompt": msg, "kind": kind})
            saved = Path(res["file"])
            self.assertEqual(saved.name, name)
            self.assertTrue(saved.is_relative_to(prod.DEST))
            self.assertNotIn("claude_text", res)
            self.assertFalse(saved.stat().st_mode & 0o111)
            self.assertEqual(res["effort_requested"], "medium")
            if kind == "data":
                self.assertEqual(json.loads(saved.read_text()), json.loads(msg))
            else:
                self.assertEqual(saved.read_text().strip(), msg.strip())
        self.assertEqual(len(list(prod.DEST.iterdir())), 4)

    def test_production_preserves_bad_result_and_never_replays(self):
        prod = self.build_context()
        with patch.object(prod, "worker", return_value={"ready": True}) as renderer:
            with self.assertRaisesRegex(r.Stop, "unverified.txt"):
                r.run("create_with_claude", {"kind": "video", "prompt": "Malformed storyboard."})
            self.assertEqual(renderer.call_count, 1)
            self.assertEqual(self.calls.read_text(), "a")
            self.assertEqual(
                next(prod.DEST.glob("*/unverified.txt")).read_text(), "Malformed storyboard."
            )

    def test_production_preflight(self):
        prod = self.build_context()
        with patch.object(prod, "worker", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(r.Stop, "No prompt sent"):
                r.run("create_with_claude", {"kind": "video", "prompt": "Example"})
        self.assertFalse(self.calls.exists())

    def test_storyboard(self):
        prod = self.build_context()
        opts = r.job_options({"kind": "video", "seconds": 8})
        scene = dict(title="A", caption="One", visual="wave", values=[220, 222])
        raw = dict(series="Sound", palette="ocean", scenes=[scene] * 2)
        valid = prod.storyboard(raw, opts)
        self.assertEqual(valid["settings"], opts)
        for bad in (
            {"visual": "command"},
            {"source": "file"},
            {"values": [900]},
            {"values": [float("nan")]},
            {"values": [False]},
            {"caption": "[[x]]"},
            {"marks": [["dot", 0, 0, 100, 100, 22, 1, ""]], "visual": "drawing"},
            {"title": "a" * 100},
            {"weight": 0},
            {"visual": "bars", "labels": []},
            {"visual": "type", "labels": []},
            {"visual": "flow", "labels": ["a"]},
        ):
            with self.assertRaises(ValueError):
                prod.storyboard({**raw, "scenes": [{**scene, **bad}, scene]}, opts)
        with self.assertRaises(ValueError):
            prod.parse_json('{"test":0,"test":1}')
        with self.assertRaises(ValueError):
            prod.storyboard({**raw, "scenes": [scene] * 5}, opts)
        with self.assertRaises(ValueError):
            prod.storyboard(raw, {**opts, "seconds": 1000})

    def test_output_root(self):
        prod = self.build_context()
        prod.DEST.symlink_to(r.ROOT / "empty", target_is_directory=True)
        with self.assertRaises(r.Stop):
            r.run("create_with_claude", {"kind": "writing", "prompt": "Example"})
        self.assertFalse(self.calls.exists())

    def test_reuse_edited_storyboard(self):
        prod = self.build_context()
        opts = r.job_options({"kind": "video", "seconds": 8})
        scene = dict(title="A", caption="One", visual="rings")
        raw = dict(series="Sound", palette="ocean", scenes=[scene] * 2)
        board = prod.storyboard(raw, opts)
        source = r.ROOT / "test.json"
        prod.write_json(source, board)
        with patch.object(prod, "worker", return_value={"verified": True}):
            a = prod.rerender(source)
            b = prod.rerender(source)
        self.assertNotEqual(a["file"], b["file"])
        self.assertFalse(self.calls.exists())

    def test_pin(self):
        with patch.object(r, "PIN", "invalid"):
            with self.assertRaisesRegex(r.Stop, "verified build"):
                r.prepare()

    def test_check_default_is_offline(self):
        terminal = io.StringIO()
        with patch.object(sys, "stdout", terminal), patch.object(sys, "stdin", io.StringIO()):
            r.check()
        self.assertIn("Next automatic choice is A", terminal.getvalue())
        self.assertFalse(self.calls.exists())

    def test_setup_requires_local_confirmation(self):
        with (
            patch.object(sys.stdin, "isatty", return_value=True),
            patch.object(sys.stdout, "isatty", return_value=True),
            patch("builtins.input", side_effect=["", "", "no"]),
            patch("builtins.print"),
        ):
            r.setup(self.data, "a")
        self.assertNotIn("a", r.state())
        self.assertFalse(self.calls.exists())

    def test_account_setup_and_usage(self):
        with (
            patch.object(sys.stdin, "isatty", return_value=True),
            patch.object(sys.stdout, "isatty", return_value=True),
            patch("builtins.input", side_effect=["", "", "OFF", "67%"]),
            patch("builtins.print"),
        ):
            r.setup({}, "c")
        self.assertEqual(r.state()["c"]["windows"]["five_hour"]["used"], 67)
        self.assertFalse(self.calls.exists())

    def test_fraction_optional(self):
        entry = self.data["a"]
        r.observe(entry, {"status": "allowed"})
        self.assertNotIn("windows", entry)
        r.observe(entry, {"status": "allowed_warning", "utilization": 0.93})
        self.assertEqual(entry["windows"]["reported"]["used"], 93)
        r.observe(entry, {"status": "rejected"})
        self.assertEqual(entry["blocked"], 0)

    def test_nested_usage(self):
        reset = int(time.time()) + 3600
        entry = self.data["c"]
        r.observe(
            entry,
            {
                "status": "allowed",
                "rateLimitType": "seven_day",
                "unifiedWindows": {
                    "seven_day": {"utilization": 0.70, "resetsAt": reset, "status": "allowed"},
                    "seven_day_overage_included": {"utilization": 1.0, "status": "rejected"},
                    "seven_day_fable": {
                        "utilization": 1.0,
                        "status": "rejected",
                        "resetsAt": reset,
                    },
                },
            },
        )
        self.assertEqual(entry["windows"]["seven_day"]["used"], 70)
        self.assertNotIn("seven_day_overage_included", entry["windows"])
        self.assertEqual(r.snapshot(self.data)["next_profile"], "c")
        self.assertEqual(r.snapshot(self.data, model="fable")["next_profile"], "a")
        self.assertEqual(entry["model_stops"]["fable"], reset)
        r.save(self.data)
        self.identity("a", subscriptionType="pro")
        status = r.run("claude_status", {})
        self.assertEqual(status["next_fable_profile"], "b")
        self.assertEqual(status["next_profile"], "c")
        self.assertFalse(self.calls.exists())

    def test_direct_model_pause(self):
        self.assertTrue(
            r.observe(self.data["a"], {"rate_limit_type": "seven_day_fable", "status": "rejected"})
        )
        self.assertEqual(r.snapshot(self.data)["next_profile"], "a")
        self.assertEqual(r.snapshot(self.data, model="fable")["next_profile"], "b")
        r.observe(self.data["c"], {"is_using_overage": True})
        self.assertTrue(self.data["c"]["credits"])

    def test_unused_profiles_never_start_claude(self):
        r.save({})
        with (
            patch.object(r, "auth", side_effect=AssertionError),
            patch.object(r, "verify_claude", side_effect=AssertionError),
        ):
            v = r.run("claude_status", {})
            self.assertIsNone(v["next_profile"])
            self.assertTrue(all(x["status"] == "not connected" for x in v["profiles"].values()))
            with self.assertRaisesRegex(r.Stop, "No eligible"):
                r.run("ask_claude", {"prompt": "No accounts"})

    def test_one_preflight_for_a_healthy_choice(self):
        r.manual_usage(self.data["b"], 80)
        r.save(self.data)
        with patch.object(r, "auth", wraps=r.auth) as probe:
            answer = r.run("ask_claude", {"prompt": "Quick check"})
            self.assertEqual(answer["profile"], "b")
            probe.assert_called_once_with("b")

    def test_unavailable_candidate_only_skipped_before_send(self):
        self.identity("a", loggedIn=False)
        with patch.object(r, "auth", wraps=r.auth) as probe:
            result = r.run("ask_claude", {"prompt": "Synthetic question"})
            self.assertEqual(result["profile"], "b")
            self.assertEqual([x.args[0] for x in probe.call_args_list], ["a", "b"])
        self.assertEqual(self.calls.read_text(), "b")
        with self.assertRaisesRegex(r.Stop, "No prompt sent"):
            r.run("ask_claude", {"prompt": "Synthetic question", "profile": "a"})
        self.assertEqual(self.calls.read_text(), "b")

    def test_status_checks_just_enabled_profiles(self):
        del self.data["b"]
        r.save(self.data)
        with patch.object(r, "auth", wraps=r.auth) as probe:
            result = r.run("claude_status", {})
            self.assertEqual([x.args[0] for x in probe.call_args_list], ["a", "c"])
            self.assertEqual(result["profiles"]["b"]["status"], "not connected")

    def test_stdio_batch_partial_frame_and_wakeup(self):
        # Protocol-only calls. Never consult a real profile, even if signed in.
        def packet(i, method, **params):
            return (
                json.dumps(dict(jsonrpc="2.0", method=method, id=i, params=params)) + "\n"
            ).encode()

        with subprocess.Popen(
            [sys.executable, "-I", "-S", r.__file__, "serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as p:
            try:
                p.stdin.write(
                    packet(1, "initialize")
                    + b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
                    + packet(2, "tools/list")
                )
                p.stdin.flush()
                self.assertEqual(json.loads(p.stdout.readline())["id"], 1)
                self.assertIn(len(json.loads(p.stdout.readline())["result"]["tools"]), (2, 5))
                time.sleep(0.45)
                partial = packet(3, "ping")
                p.stdin.write(partial[:20])
                p.stdin.flush()
                time.sleep(0.4)
                p.stdin.write(partial[20:] + packet(4, "ping", padding="x" * 80000))
                p.stdin.flush()
                self.assertEqual([json.loads(p.stdout.readline())["id"] for _ in range(2)], [3, 4])
                time.sleep(0.4)
                p.stdin.close()
                self.assertEqual(p.wait(timeout=4), 0)
            finally:
                if p.poll() is None:
                    p.kill()


if __name__ == "__main__":
    unittest.main(verbosity=2)
