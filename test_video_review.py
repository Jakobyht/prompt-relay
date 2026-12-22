"""Offline checks for Prompt Relay's video route. No service is contacted."""

import contextlib
import importlib.util
import io
import json
import subprocess as sp
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("video", Path(__file__).with_name("review_video.py"))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test = tempfile.TemporaryDirectory()
        cls.addClassCleanup(test.cleanup)
        cls.root = Path(test.name)
        cls.video = cls.root / "sample.mp4"
        cls.silent = cls.root / "mute.mp4"
        sp.run(
            [
                v.FF,
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:r=20:s=180x108:d=7.4",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=600:duration=7.4",
                "-threads",
                "1",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                str(cls.video),
            ],
            check=True,
        )
        sp.run(
            [v.FF, "-v", "error", "-i", str(cls.video), "-an", "-c:v", "copy", str(cls.silent)],
            check=True,
        )

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name)
        self.media = self.d / "samples"

    def test_seek_and_sound(self):
        m = v.prepare(self.video, self.media, 1.25, 4.5, 4)
        self.assertEqual(len(m["windows"]), 2)
        self.assertEqual(
            [p["time"] for w in m["windows"] for p in w["pictures"]],
            [1.25 + k / 4 for k in range(13)],
        )
        self.assertEqual(sum(w["audio_seconds"] for w in m["windows"]), 3.25)
        for w in m["windows"]:
            types = [b["type"] for b in v.pack(self.media, w)]
            self.assertEqual(types[-1], "audio")
            self.assertEqual(types.count("image"), len(w["pictures"]))

    def test_partial_last_second(self):
        m = v.prepare(self.video, self.media, 0, None, 1)
        self.assertEqual(m["windows"][-1]["pictures"][-1]["time"], 7)

    def test_intentionally_silent(self):
        m = v.prepare(self.silent, self.media, 0, 1.5, 2)
        self.assertFalse(m["audio"])
        self.assertNotIn("audio", [b["type"] for b in v.pack(self.media, m["windows"][0])])

    def test_existing_folder(self):
        self.media.mkdir()
        with self.assertRaises(FileExistsError):
            v.prepare(self.video, self.media, 0, 1, 1)

    def test_bad_inputs(self):
        for start, end in ((-1, 4), (1, 1), (3, 2), (0, 10), (0, float("nan"))):
            with self.assertRaises(v.Stop):
                v.prepare(self.video, self.media, start, end, 1)
        for focus in ["", "~/secret", "a@example.org", "https://example.org", "b" * 701]:
            with self.assertRaises(v.Stop):
                v.validate_focus(focus)

    def test_mcp_rejects_bad_requests(self):
        v.prepare(self.video, self.media, 0, 1, 1)
        stream = io.BytesIO()
        for i, args in enumerate(
            [{"index": -1}, {"index": 2}, {"index": True}, {"index": 1, "path": "/other"}]
        ):
            stream.write(
                (
                    json.dumps(
                        {
                            "id": i,
                            "method": "tools/call",
                            "params": {"name": "read_window", "arguments": args},
                        }
                    )
                    + "\n"
                ).encode()
            )
        stream.seek(0)
        out = io.StringIO()
        with (
            patch.object(v.sys, "stdin", io.TextIOWrapper(stream)),
            contextlib.redirect_stdout(out),
        ):
            v.serve(self.media)
        self.assertTrue(
            all(json.loads(line)["result"]["isError"] for line in out.getvalue().splitlines())
        )
        self.assertFalse(list(self.media.glob("served-*")))

    def test_reject_incomplete_coverage_or_missing_sound(self):
        m = v.prepare(self.video, self.media, 0, 3.25, 4)
        ans = {
            "picture": "sampled",
            "sound": "heard",
            "seen": "red",
            "heard": "tone",
            "findings": [],
        }
        v.validate(ans, m, [1, 2])
        for reply, served in [
            (ans, [1]),
            ({**ans, "sound": "unavailable"}, [1, 2]),
            ({**ans, "heard": ""}, [1, 2]),
            ({**ans, "findings": [{"start": 2, "end": 6}]}, [1, 2]),
        ]:
            with self.assertRaises(v.Stop):
                v.validate(reply, m, served)

    def test_failed_call_never_retries(self):
        m = v.prepare(self.video, self.media, 0, 1, 1)
        dest = self.d / "review"
        with patch.object(
            v.sp, "run", return_value=sp.CompletedProcess([], 1, "", "failure")
        ) as call:
            with self.assertRaises(v.Stop):
                v.send(self.media, m, "test", dest, self.video)
            self.assertEqual(call.call_count, 1)
            cmd = call.call_args[0][0]
            self.assertIn("--no-subagents", cmd)
            self.assertIn("project_doc_max_bytes=0", cmd)
            self.assertIn("skills.include_instructions=false", cmd)
            self.assertIn('model_reasoning_effort="medium"', cmd)
            self.assertIn("read-only", cmd)
            self.assertNotIn(str(self.video), " ".join(cmd))
            self.assertNotIn("OPENAI_API_KEY", call.call_args.kwargs["env"])
        self.assertTrue((dest / "incomplete.json").exists())
        self.assertFalse((dest / "feedback.json").exists())


if __name__ == "__main__":
    unittest.main()
