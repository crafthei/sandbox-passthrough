#!/usr/bin/env python3
# Copyright 2026 The sandbox-passthrough Authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Run a command inside a sandbox, preferring the Sandboxie MCP bridge.

Three ways to get a command to run inside a box, and the order matters:

1. The ``sandboxie`` MCP server's ``box_run`` tool. It hands the command to
   Sandboxie-Plus itself, shows the user the exact line before anything runs,
   and returns the result. No polling, no temp files, nothing to clean up.
2. ``Start.exe`` with a generated batch file, which is what
   :mod:`sbx_exec` does. It works without any MCP, at the cost of writing a
   batch into the overlay, waiting out the visibility delay, and polling for a
   completion marker.
3. Nothing. When neither is available the caller needs to know that plainly
   rather than receive a command that silently did not run.

This module does not call MCP itself -- an MCP server is reachable from the
agent harness, not from a plain Python process. What it does is decide which
path applies and say so, so the caller (an agent, a script, a person) can act
on the answer instead of guessing.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

DEFAULT_START = r"C:\Program Files\Sandboxie-Plus\Start.exe"


def find_start():
    """Return the Start.exe path, or None when Sandboxie is not installed."""
    candidates = [
        os.environ.get("SBIE_START", ""),
        DEFAULT_START,
        r"C:\Program Files\Sandboxie\Start.exe",
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def mcp_available() -> bool:
    """Best-effort check for a reachable Sandboxie MCP bridge.

    There is no reliable way to ask "is an MCP server attached" from inside a
    script: the transport belongs to the harness. So this reports whether the
    pieces that *would* be needed are present, and the caller decides. An agent
    that already knows it has the tool should not bother calling this.
    """
    env = os.environ.get("SANDBOXIE_MCP", "").strip().lower()
    if env in ("1", "true", "yes"):
        return True
    if env in ("0", "false", "no"):
        return False
    return False


def plan(box: str, command: str, reason: str = "") -> dict:
    """Decide how this command should reach the box.

    Returns a dict with ``path`` set to one of ``"mcp"``, ``"start"`` or
    ``"none"``, plus the arguments the chosen path needs.
    """
    start = find_start()

    if mcp_available():
        return {
            "path": "mcp",
            "tool": "box_run",
            "args": {"box": box, "command": command,
                     "reason": reason or "run a command inside the sandbox"},
        }

    if start:
        return {
            "path": "start",
            "start": start,
            "args": {"box": box, "command": command},
            "note": ("no MCP bridge detected; falling back to Start.exe "
                     "injection, which writes a batch file and polls for a "
                     "completion marker"),
        }

    return {
        "path": "none",
        "reason": ("neither a Sandboxie MCP bridge nor Start.exe is available; "
                   "install Sandboxie-Plus or attach the MCP server"),
    }


def execute(box: str, command: str, reason: str, timeout: int,
            outdir: str) -> dict:
    """Carry out the plan for the ``start`` path; report what others need."""
    decision = plan(box, command, reason)

    if decision["path"] == "mcp":
        return {
            "executed": False,
            "path": "mcp",
            "action": "call the box_run tool with these arguments",
            "args": decision["args"],
        }

    if decision["path"] == "none":
        return {"executed": False, "path": "none",
                "reason": decision["reason"]}

    import sbx_exec
    code, text, kept = sbx_exec.run(box, command, timeout, False, outdir)
    return {
        "executed": True,
        "path": "start",
        "exit": code,
        "output": text,
        "kept_output": str(kept) if kept else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--box", required=True)
    ap.add_argument("--reason", default="")
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--outdir", default=r"C:\sbx_probe")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--dry-run", action="store_true",
                    help="only report which path would be used")
    ap.add_argument("command", nargs=argparse.REMAINDER,
                    help="command to run inside the box")
    args = ap.parse_args()

    # argparse.REMAINDER keeps a leading "--" so the command can start with a
    # dash; drop it here rather than asking every caller to remember.
    parts = list(args.command)
    if parts and parts[0] == "--":
        parts = parts[1:]
    command = " ".join(parts).strip()
    if not command:
        print("no command given", file=sys.stderr)
        return 2

    if args.dry_run:
        decision = plan(args.box, command, args.reason)
        print(json.dumps(decision, ensure_ascii=False, indent=2))
        return 0

    result = execute(args.box, command, args.reason, args.timeout, args.outdir)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        if result.get("executed"):
            print("exit:", result["exit"])
            print(result["output"])
        elif result["path"] == "mcp":
            print("Use the MCP box_run tool:")
            print(json.dumps(result["args"], ensure_ascii=False, indent=2))
        else:
            print("cannot run:", result["reason"])
    return 0 if result.get("exit", 0) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())