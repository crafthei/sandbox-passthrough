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
"""Run a command inside a Sandboxie box from the host.

Sandboxie uses a copy-on-write overlay, not a VM: the host can read and write
the overlay while sandboxed processes see the merged virtual view.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path, PureWindowsPath

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except AttributeError:
    pass

DEFAULT_START = r"C:\Program Files\Sandboxie-Plus\Start.exe"
DEFAULT_ROOT = Path(r"C:\Sandbox")
DEFAULT_OUTDIR = r"C:\sbx_probe"


def find_start() -> Path:
    candidates = [
        os.environ.get("SBIE_START", ""),
        DEFAULT_START,
        r"C:\Program Files\Sandboxie\Start.exe",
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return Path(c)
    raise FileNotFoundError("Start.exe not found; set SBIE_START")


def overlay_root(box: str) -> Path:
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    root = Path(os.environ.get("SBIE_ROOT", str(DEFAULT_ROOT)))
    return root / user / box


def list_boxes() -> list[str]:
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    base = Path(os.environ.get("SBIE_ROOT", str(DEFAULT_ROOT))) / user
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir())


def host_path_for_sandbox(box: str, sandbox_path: str) -> Path:
    p = PureWindowsPath(sandbox_path)
    drive = (p.drive[:1] or "C").upper()
    rel = p.relative_to(p.anchor) if p.anchor else p
    return overlay_root(box) / "drive" / drive / rel


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "mbcs", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def run(box: str, command: str, timeout: int, keep: bool,
        outdir: str) -> tuple[int, str, Path | None]:
    start = find_start()
    ident = f"_sbx_exec_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    base = PureWindowsPath(outdir)
    bat_sb = str(base / f"{ident}.bat")
    out_sb = str(base / f"{ident}.txt")
    done_sb = str(base / f"{ident}.done")
    bat_host = host_path_for_sandbox(box, bat_sb)
    out_host = host_path_for_sandbox(box, out_sb)
    done_host = host_path_for_sandbox(box, done_sb)
    bat_host.parent.mkdir(parents=True, exist_ok=True)

    has_redirect = bool(re.search(r"(?<!\^)[>|]", command))
    if has_redirect:
        bat = (
            "@echo off\r\n"
            f"{command}\r\n"
            f"echo __EXIT__%errorlevel%>> {done_sb}\r\n"
        )
        marker_host = done_host
        capture = False
    else:
        bat = (
            "@echo off\r\n"
            f"{command} > {out_sb} 2>&1\r\n"
            f"echo __EXIT__%errorlevel%>> {out_sb}\r\n"
        )
        marker_host = out_host
        capture = True

    try:
        bat_host.write_text(bat, encoding="mbcs")
    except LookupError:
        bat_host.write_text(bat, encoding="gb18030")
    time.sleep(1.5)

    args = [str(start), f"/box:{box}", "/silent", "cmd.exe", "/c", bat_sb]
    try:
        subprocess.run(args, timeout=10, check=False)
    except subprocess.TimeoutExpired:
        pass

    deadline = time.time() + timeout
    text = ""
    code = None
    while time.time() < deadline:
        if marker_host.exists():
            marker = _decode(marker_host.read_bytes())
            m = re.search(r"__EXIT__(-?\d+)", marker)
            if m:
                code = int(m.group(1))
                if capture:
                    text = marker[: m.start()].rstrip()
                break
        time.sleep(0.25)
    if code is None:
        code = 124
        text = f"(timeout after {timeout}s)"
    elif not capture:
        text = "(output redirected by command)"

    for p in (bat_host, done_host):
        try:
            p.unlink()
        except OSError:
            pass
    if not keep:
        try:
            out_host.unlink()
        except OSError:
            pass
        out_host = None
    return code, text, out_host


def probe(box: str, outdir: str, probe_paths: list[str]) -> int:
    print(f"start: {DEFAULT_START}")
    try:
        print(f"start_exists: {find_start().is_file()}")
    except FileNotFoundError as e:
        print(f"start_exists: False ({e})")
    root = overlay_root(box)
    print(f"overlay_root: {root}")
    print(f"overlay_exists: {root.is_dir()}")
    for drive in ("C", "D"):
        d = root / "drive" / drive
        print(f"drive_{drive}: {d} exists={d.is_dir()}")
    print(f"outdir: {outdir}")
    for sandbox_path in probe_paths:
        host = host_path_for_sandbox(box, sandbox_path)
        print(f"{sandbox_path}: host={host} exists={host.exists()}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--box", default=None, help="Sandboxie box name; falls back to SBIE_BOX")
    ap.add_argument("--outdir", default=None, help="sandbox-visible output dir; falls back to SBIE_PROBE_DIR")
    ap.add_argument("--timeout", type=int, default=60, help="seconds")
    ap.add_argument("--keep", action="store_true", help="keep the output file")
    ap.add_argument("--probe", action="store_true", help="print overlay paths and exit")
    ap.add_argument("--probe-path", action="append", default=[], help="extra sandbox path to probe; repeatable")
    ap.add_argument("command", nargs=argparse.REMAINDER, help="command after --")
    args = ap.parse_args()

    box = args.box or os.environ.get("SBIE_BOX")
    if not box:
        candidates = list_boxes()
        msg = "ERROR: --box or SBIE_BOX required"
        if candidates:
            msg += "; candidates: " + ", ".join(candidates)
        print(msg, file=sys.stderr)
        return 2
    outdir = args.outdir or os.environ.get("SBIE_PROBE_DIR") or DEFAULT_OUTDIR

    if args.probe:
        return probe(box, outdir, args.probe_path)
    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("ERROR: no command; use --probe or pass a command after --", file=sys.stderr)
        return 2
    cmd = command[0] if len(command) == 1 else subprocess.list2cmdline(command)
    try:
        code, text, out = run(box, cmd, args.timeout, args.keep, outdir)
    except FileNotFoundError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print(f"exit={code}")
    print(text.rstrip() if text.strip() else "(no output)")
    if out:
        print(f"output_file={out}")
    return 0 if code == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())