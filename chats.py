"""Opt-in native conversations. The caller holds the relay lock for each operation."""

import contextlib
import json
import os
import re
import sqlite3
import stat
import tempfile
import uuid
from pathlib import Path

FIELDS = {"new_chat", "chat", "context"}
PATTERN = r"^[a-z][a-z0-9-]{0,47}$"
MAX_CHATS = 100
SCHEMA = {
    "new_chat": {
        "type": "string",
        "pattern": PATTERN,
        "description": "Create a separate saved public chat under this new short name. Never combine with chat.",
    },
    "chat": {
        "type": "string",
        "pattern": PATTERN,
        "description": "Continue this exact saved name from list_chats. Omit both names for a temporary one-off.",
    },
    "context": {
        "type": "string",
        "minLength": 1,
        "maxLength": 160,
        "description": "New chat only. Short public purpose visible to the other host and included in the opening turn.",
    },
}
LIST_TOOL = {
    "name": "list_chats",
    "description": "List saved relay names and public purposes on the receiving side. No prompts, transcripts or personal chat search.",
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    "annotations": {"readOnlyHint": True, "openWorldHint": False},
}


def valid_id(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        return False


class Book:
    def __init__(self, root, home, target, error):
        self.target = target
        self.root = root
        self.home = home
        self.error = error
        self.path = root / "chats.json"
        self.data = self._read()
        self.rows = self.data[target]

    def _read(self):
        try:
            if not self.path.exists() and not self.path.is_symlink():
                return {"claude": {}, "codex": {}}
            with os.fdopen(
                os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
            ) as f:
                s = os.fstat(f.fileno())
                if (
                    not stat.S_ISREG(s.st_mode)
                    or s.st_mode & 0o077
                    or s.st_uid != os.getuid()
                    or s.st_size > 1024 * 1024
                ):
                    raise ValueError
                data = json.load(f)
            if not isinstance(data, dict) or set(data) != {"claude", "codex"}:
                raise ValueError
            for target, entries in data.items():
                if not isinstance(entries, dict) or len(entries) > MAX_CHATS:
                    raise ValueError
                seen = set()
                for name, row in entries.items():
                    if (
                        not re.fullmatch(PATTERN, name)
                        or not isinstance(row, dict)
                        or row.get("name") != name
                    ):
                        raise ValueError
                    if (
                        type(row["turns"]) is not int
                        or row["turns"] < 0
                        or type(row["pending"]) is not bool
                    ):
                        raise ValueError
                    if not isinstance(row["context"], str) or len(row["context"]) > 160:
                        raise ValueError
                    if target == "claude" and (
                        row["slot"] not in ("a", "b", "c")
                        or not re.fullmatch(r"[a-f0-9]{64}", row["owner"])
                    ):
                        raise ValueError
                    if row["id"] is None and target == "codex" and row["pending"]:
                        continue
                    if not valid_id(row["id"]) or row["id"] in seen:
                        raise ValueError
                    seen.add(row["id"])
            return data
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            raise self.error("Cannot verify the private chat index. No prompt sent.") from None

    def save(self):
        with tempfile.NamedTemporaryFile("w", dir=self.root, delete=False) as f:
            dest = Path(f.name)
            json.dump(self.data, f, ensure_ascii=False, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.replace(dest, self.path)
        finally:
            dest.unlink(missing_ok=True)

    def transcript(self, row):
        """Identify one exact native session without reading any messages."""
        sid = row["id"]
        if not valid_id(sid):
            raise self.error("Invalid native chat ID. No prompt sent.")
        try:
            if self.target == "claude":
                base = self.root / row["slot"] / "projects"
                (path,) = base.glob("*/" + sid + ".jsonl")
            else:
                base = self.home / ".codex" / "sessions"
                db = base.parent / "state_5.sqlite"
                if db.resolve() != db or not db.is_file():
                    raise ValueError
                with contextlib.closing(
                    sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)
                ) as conn:
                    ((location,),) = conn.execute(
                        "SELECT rollout_path FROM threads WHERE id=? AND archived=0", (sid,)
                    ).fetchall()
                path = Path(location)
                if not path.name.endswith("-" + sid + ".jsonl"):
                    raise ValueError
            s = path.lstat()
            if (
                not path.is_relative_to(base)
                or path.resolve() != path
                or not stat.S_ISREG(s.st_mode)
                or s.st_uid != os.getuid()
                or not s.st_size
            ):
                raise ValueError
            return path, [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]
        except (sqlite3.Error, OSError, TypeError, ValueError, RuntimeError):
            raise self.error(
                "Saved chat unavailable, archived or ambiguous. Check the local session. No fallback."
            ) from None

    def summary(self):
        items = []
        for name, row in self.rows.items():
            state = "pending" if row["pending"] else "ready"
            if state == "ready":
                try:
                    if self.transcript(row)[1] != row.get("stamp"):
                        state = "changed"
                except self.error:
                    state = "unavailable"
            items.append(
                {"chat": name, "context": row["context"], "turns": row["turns"], "state": state}
            )
        return {"target": self.target, "chats": items}

    def name(self, value):
        if not isinstance(value, str) or not re.fullmatch(PATTERN, value):
            raise self.error(
                "Use a short lowercase chat name starting with a letter. No prompt sent."
            )
        return value

    def lookup(self, name):
        row = self.rows.get(self.name(name))
        if row is None:
            raise self.error(
                "Unknown chat. Use list_chats or explicitly create a new chat. No prompt sent."
            )
        return row

    def prepare(self, args):
        create = "new_chat" in args
        if create == ("chat" in args) or ("context" in args and not create):
            raise self.error(
                "Choose either new_chat with optional context or chat. No prompt sent."
            )
        name = self.name(args["new_chat" if create else "chat"])
        if create:
            if name in self.rows:
                raise self.error(
                    "Chat name taken. Use chat to continue or choose a separate name. No prompt sent."
                )
            if len(self.rows) >= MAX_CHATS:
                raise self.error("Chat index full. Forget an unused name first. No prompt sent.")
            return {
                "name": name,
                "context": args.get("context", ""),
                "turns": 0,
                "id": str(uuid.uuid4()) if self.target == "claude" else None,
                "pending": False,
            }
        row = self.lookup(name)
        if row["pending"]:
            raise self.error("Last delivery uncertain. Inspect the saved chat locally. No resend.")
        self.check(row)
        return row

    def check(self, row):
        path, stamp = self.transcript(row)
        if row.get("stamp") != stamp:
            raise self.error(
                "Chat changed outside the relay. Review it locally and link again. No prompt sent."
            )
        return path

    def begin(self, row):
        """Reserve before sending. Interrupted or uncertain deliveries cannot be replayed."""
        if self._read() != self.data:
            raise self.error("Chat names changed during preparation. No prompt sent.")
        if row["name"] in self.rows:
            self.check(row)
        row["pending"] = True
        self.rows[row["name"]] = row
        self.save()

    def finish(self, row, sid):
        if (
            self._read() != self.data
            or not valid_id(sid)
            or self.rows.get(row["name"]) is not row
            or not row["pending"]
            or row["id"] not in (sid, None)
            or any(r["id"] == sid and k != row["name"] for k, r in self.rows.items())
        ):
            raise self.error("Unexpected chat ID. Delivery uncertain. No retry.")
        row["id"] = sid
        try:
            stamp = self.transcript(row)[1]
            if stamp == row.get("stamp"):
                raise self.error("Session did not advance.")
            row["stamp"] = stamp
            row["turns"] += 1
            row["pending"] = False
            self.save()
        except (self.error, OSError):
            raise self.error(
                "Reply received but session persistence unconfirmed. Inspect locally. No retry."
            ) from None
        return {"chat": row["name"], "turn": row["turns"]}

    def link(self, row, sid):
        if not valid_id(sid) or any(entry["id"] == sid for entry in self.rows.values()):
            raise self.error("Use an unlinked, exact native session UUID.")
        row["id"] = sid
        row["stamp"] = self.transcript(row)[1]
        self.rows[row["name"]] = row
        self.save()
