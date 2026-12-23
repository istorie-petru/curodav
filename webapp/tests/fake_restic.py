#!/usr/bin/env python3
"""A stand-in for restic for tests on a machine without it: the calls src/restic_backup.py makes, with a repository that is a
folder of whole copies. It keeps restic's rules that matter here: the password, the paths inside a snapshot, the excludes and the
exit codes. FAKE_RESTIC_FAIL=<command> makes that command fail. Every call is a line in `<repo>/calls` (never the password)."""

import fnmatch
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


def stop(message, code=1):
    sys.stderr.write(f"Fatal: {message}\n")
    sys.exit(code)


def skipped(path, patterns):
    for p in patterns:
        if "/" not in p:
            if fnmatch.fnmatchcase(path.name, p):
                return True
        elif re.fullmatch(p_to_regex(p), str(path)):
            return True
    return False


def p_to_regex(pattern):
    out, i = "", 0
    while i < len(pattern):
        c = pattern[i]
        if c == "\\":
            out, i = out + re.escape(pattern[i + 1]), i + 2
            continue
        out += "[^/]*" if c == "*" else re.escape(c)
        i += 1
    return out


def copy(source, target, patterns):
    if skipped(source, patterns):
        return
    if source.is_symlink():
        target.symlink_to(os.readlink(source))
    elif source.is_dir():
        target.mkdir(parents=True, exist_ok=True)
        for child in sorted(source.iterdir()):
            copy(child, target / child.name, patterns)
    elif source.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def main(argv):
    assert argv[0] == "--repo" and "--no-cache" in argv
    repo, args = Path(argv[1]), [a for a in argv[2:] if a != "--no-cache"]
    command, rest = args[0], args[1:]
    key_file = Path(os.environ["RESTIC_PASSWORD_FILE"])
    assert key_file.stat().st_mode & 0o077 == 0, "the password file is the owner's alone"
    key = hashlib.sha256(key_file.read_bytes()).hexdigest()
    if command == os.environ.get("FAKE_RESTIC_FAIL"):
        stop("the disk said no")
    if command == "init":
        if (repo / "config").exists():
            stop("config file already exists")
        (repo / "snapshots").mkdir(parents=True)
        (repo / "config").write_text(key)
        return
    if not (repo / "config").exists():
        stop("repository does not exist", 10)
    if (repo / "config").read_text() != key:
        stop("wrong password or no key found", 12)
    with open(repo / "calls", "a", encoding="utf-8") as log:
        log.write(json.dumps(args) + "\n")
    kept = sorted((repo / "snapshots").glob("*"), key=lambda p: (p / "at").read_text())
    if command == "backup":
        patterns = [a.split("=", 1)[1] for a in rest if a.startswith("--exclude=")]
        targets = [a for i, a in enumerate(rest) if not a.startswith("--") and rest[i - 1] not in ("--host", "--tag")]
        number = f"{len(kept) + 1}{datetime.now().timestamp()}"
        sid = hashlib.sha256(number.encode()).hexdigest()
        tree = repo / "snapshots" / sid / "tree"
        tree.mkdir(parents=True)
        (repo / "snapshots" / sid / "at").write_text(datetime.now(timezone.utc).isoformat())
        sizes = repo / "snapshots" / sid / "summary"
        (repo / "snapshots" / sid / "tags").write_text(json.dumps([rest[i + 1] for i, a in enumerate(rest) if a == "--tag"]))
        for target in targets:
            if target == ".":
                for child in sorted(Path.cwd().iterdir()):
                    copy(child, tree / child.name, patterns)
            else:
                copy(Path(target), tree / target.lstrip("/"), patterns)
        total = sum(p.stat().st_size for p in tree.rglob("*") if p.is_file())
        sizes.write_text(json.dumps({"total_bytes_processed": total, "data_added": total}))
        print(json.dumps({"message_type": "status"}))
        print(json.dumps({"message_type": "summary", "snapshot_id": sid, "data_added": 1}))
    elif command == "snapshots":
        print(json.dumps([{"id": p.name, "time": (p / "at").read_text(), "tags": json.loads((p / "tags").read_text()),
                          "summary": json.loads((p / "summary").read_text())} for p in kept]))
    elif command in ("dump", "restore", "stats"):
        chosen = [p for p in kept if p.name.startswith(rest[0])]
        if len(chosen) != 1:
            stop("no matching ID found")
        tree = chosen[0] / "tree"
        if command == "dump":
            wanted = tree / rest[1].lstrip("/")
            if not wanted.is_file():
                stop(f'path "{rest[1]}": not found')
            sys.stdout.buffer.write(wanted.read_bytes())
        elif command == "stats":
            print(json.dumps({"total_size": sum(p.stat().st_size for p in tree.rglob("*") if p.is_file())}))
        else:
            shutil.copytree(tree, rest[rest.index("--target") + 1], dirs_exist_ok=True, symlinks=True)
    elif command not in ("forget", "check", "unlock", "cat"):
        stop(f"unknown command {command}")


if __name__ == "__main__":
    main(sys.argv[1:])
