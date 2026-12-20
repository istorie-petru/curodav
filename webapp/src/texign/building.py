"""Running texign-build so its steps can be watched: each step it starts ("  4. LuaLaTeX — pass 2 ...") is told as it comes,
for the Export window (István 2026-12-20: exporting is a process the user sees)."""

from __future__ import annotations

import os
import re
import subprocess
import time

_BUILD_STEP = re.compile(r"^\s*(\d)\.\s+(\S+)(?:.*?pass (\d+))?")
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def step(line: str) -> str:
    """The step texign-build has started, from its "  4. LuaLaTeX — pass 2 (references, margin)" line: pass:N, biber, glossary, index."""
    line = _ANSI.sub("", line)
    found = _BUILD_STEP.match(line)
    if not found or "not needed" in line:  # "2. Biber — bibliography  not needed": no step was taken
        return ""
    number, tool, again = found.groups()
    if number == "1":
        return "pass:1"
    if number == "4":
        return f"pass:{again or 2}"
    if number == "2":
        return "biber"
    return "glossary" if tool.startswith("bib2gls") else "index"


def run(command: list[str], folder, on_stage, timeout: float = 600) -> tuple[int, str]:
    """Runs texign-build reading its output as it comes, so each step it starts is told to `on_stage` (the Export window)."""
    proc = subprocess.Popen(command, cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    out, told, end = b"", "", time.monotonic() + timeout
    start = 0  # where the line not yet finished begins: every line a chunk brings is read, not only its last one
    try:
        while True:
            chunk = os.read(proc.stdout.fileno(), 4096)
            if not chunk:
                break
            out += chunk
            for line in out[start:].decode("utf-8", "replace").split("\n"):
                now = step(line)
                if now and now != told:
                    told = now
                    on_stage(now)
            start = out.rfind(b"\n") + 1
            if time.monotonic() > end:
                proc.kill()
                out += b"\ntimed out"
                break
        code = proc.wait(timeout=10)
    finally:
        proc.stdout.close()
    return (-1 if b"\ntimed out" in out[-12:] else code), out[:1_000_000].decode("utf-8", "replace")
