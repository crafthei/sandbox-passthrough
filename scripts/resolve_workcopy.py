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
r"""Resolve a sandbox-visible path to the real file on disk.

A sandboxed application names a path as it sees it, e.g.
``D:\work\data\report.xlsx``. Because Sandboxie redirects the filesystem
through a copy-on-write overlay, that file may live in two places, or nowhere
yet. This module decides which one, in a fixed order, and reports the choice so
the operator can see which copy was touched.

Order:
    1. sandbox overlay   <SANDBOX_ROOT>\<user>\<box>\drive\<DRIVE>\...
    2. host original     <DRIVE>:\...
    3. create            in the overlay, so the app sees it

The tail of the virtual path (everything after the drive letter) identifies
the file. Globbing on the tail is what makes this robust: the drive letter
and the box name both vary between sessions.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from dataclasses import dataclass, asdict

DEFAULT_SANDBOX_ROOT = r"C:\Sandbox"


@dataclass
class Resolution:
    virtual: str
    path: str
    origin: str          # "overlay" | "host" | "created" | "missing"
    candidates: list

    def as_dict(self) -> dict:
        return asdict(self)


def split_virtual(virtual: str):
    """Split ``D:\\work\\a.txt`` into ("D", "work/a.txt")."""
    p = virtual.replace("\\", "/").strip()
    if len(p) >= 2 and p[1] == ":":
        return p[0].upper(), p[2:].lstrip("/")
    return "", p.lstrip("/")


def overlay_candidates(virtual: str, sandbox_root: str):
    drive, tail = split_virtual(virtual)
    if not drive:
        return []
    pattern = os.path.join(sandbox_root, "*", "*", "drive", drive, *tail.split("/"))
    return sorted(glob.glob(pattern))


def host_candidates(virtual: str):
    drive, tail = split_virtual(virtual)
    if not drive:
        return []
    return [os.path.join(drive + ":", *tail.split("/"))]


def resolve(virtual: str, sandbox_root: str = DEFAULT_SANDBOX_ROOT,
            prefer: str = "overlay") -> Resolution:
    """Resolve ``virtual`` to a real path.

    ``prefer`` decides the winner when both an overlay copy and a host copy
    exist. Overlay is the default because that is what the sandboxed app sees.
    """
    over = [p for p in overlay_candidates(virtual, sandbox_root) if os.path.isfile(p)]
    host = [p for p in host_candidates(virtual) if os.path.isfile(p)]
    allc = over + host

    if prefer == "host" and host:
        return Resolution(virtual, host[0], "host", allc)
    if over:
        return Resolution(virtual, over[0], "overlay", allc)
    if host:
        return Resolution(virtual, host[0], "host", allc)

    # Nothing exists yet: the overlay is where a new file must go, because
    # that is the only copy the sandboxed app can see.
    drive, tail = split_virtual(virtual)
    if not drive:
        return Resolution(virtual, "", "missing", [])
    boxes = sorted(glob.glob(os.path.join(sandbox_root, "*", "*", "drive", drive)))
    base = boxes[0] if boxes else os.path.join(sandbox_root, "*", "*", "drive", drive)
    target = os.path.join(base, *tail.split("/"))
    return Resolution(virtual, target, "created", [])


def describe(res: Resolution) -> str:
    label = {
        "overlay": "命中覆盖层",
        "host": "命中宿主",
        "created": "新建（覆盖层）",
        "missing": "无法解析",
    }[res.origin]
    return f"{label}: {res.path}" if res.path else f"{label}: {res.virtual}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("virtual",
                    help=r"path as the sandboxed app sees it, e.g. D:\work\a.xlsx")
    ap.add_argument("--sandbox-root", default=DEFAULT_SANDBOX_ROOT)
    ap.add_argument("--prefer", choices=["overlay", "host"], default="overlay")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    res = resolve(args.virtual, args.sandbox_root, args.prefer)
    if args.json:
        print(json.dumps(res.as_dict(), ensure_ascii=False, indent=2))
    else:
        print(describe(res))
        for c in res.candidates:
            print("  candidate:", c)
    return 0 if res.origin != "missing" else 1


if __name__ == "__main__":
    sys.exit(main())