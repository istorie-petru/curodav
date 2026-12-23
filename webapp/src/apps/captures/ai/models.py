"""The models Captures' AI uses, kept in `<data>/apps/captures/models/<name>/`: Immich's own ONNX exports from Hugging Face.

- `clip`: immich-app/ViT-B-16-SigLIP2__webli, a picture and a sentence in any language as vectors that can be compared (smart search,
  duplicates). Apache-2.0.
- `faces`: immich-app/buffalo_l, InsightFace's face finder (SCRFD) and face reader (ArcFace). Licensed for non-commercial use only.

`curodav-ctl apps captures ai install` runs `python -m src.apps.captures.ai.models install`: each file is downloaded next to its
place, checked against the SHA-256 (or git blob hash) the Hugging Face listing gives for that revision, and only then put in place.
Then the text model's word table is made 8-bit ([lighten], with the `onnx` package of the "ai" extra): a search needs about 0.9 GB
instead of 1.5 GB with the same results (measured 2026-12-20, CP-16), and the original goes; if that fails the original stays.
`remove` deletes the folder, both copies with it. Nothing here runs at start-up or in tests: without the models Captures works as before.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ....log import get_logger

logger = get_logger(__name__)
HUB = "https://huggingface.co"
AGENT = "Curodav-Captures/1.0"
NEEDED = ("onnxruntime", "numpy", "tokenizers")  # the "ai" extra; its "onnx" is needed only to install
TEXT = "textual/model.onnx"
LIGHT = "textual/model.light.onnx"  # TEXT with its word table in 8 bits, made at install


@dataclass(frozen=True)
class Model:
    name: str
    repo: str
    files: tuple[str, ...]
    licence: str


MODELS = {
    "clip": Model("clip", "immich-app/ViT-B-16-SigLIP2__webli",
                  ("config.json", "textual/model.onnx", "textual/tokenizer.json", "visual/model.onnx", "visual/preprocess_cfg.json"), "Apache-2.0"),
    "faces": Model("faces", "immich-app/buffalo_l", ("detection/model.onnx", "recognition/model.onnx"), "non-commercial (InsightFace)"),
}


def folder(data: Path, name: str) -> Path:
    return Path(data) / "models" / name


def installed(data: Path, name: str) -> bool:
    model = MODELS[name]
    root = folder(data, name)
    return all((root / f).is_file() or (f == TEXT and (root / LIGHT).is_file()) for f in model.files)


def text_model(data: Path) -> Path:
    """The search text model the engine loads: the light copy when the install made one."""
    root = folder(data, "clip")
    return root / LIGHT if (root / LIGHT).is_file() else root / TEXT


def lighten(data: Path, say=print) -> bool:  # noqa: T201  the ctl command's output
    """Makes the 8-bit copy of the text model's word table (the Gather weights) and lets the original go. False, with the original
    kept, when the `onnx` package is missing or the copy cannot be made."""
    root = folder(data, "clip")
    source, target = root / TEXT, root / LIGHT
    part = target.with_name(target.name + ".part")
    try:
        from onnxruntime.quantization import QuantType, quantize_dynamic

        quantize_dynamic(str(source), str(part), op_types_to_quantize=["Gather"], weight_type=QuantType.QInt8)
        os.replace(part, target)
    except Exception as exc:  # noqa: BLE001  any failure keeps the original, which works as before
        part.unlink(missing_ok=True)
        logger.warning("captures ai: the light text model could not be made, the original stays: %s", exc)
        say(f"  {TEXT}: kept as it is (the light copy could not be made: {exc})")
        return False
    source.unlink()
    say(f"  {LIGHT}: made, {target.stat().st_size / 1048576:.0f} MB")
    return True


def libraries() -> list[str]:
    """The packages of the "ai" extra that are missing."""
    return [n for n in NEEDED if importlib.util.find_spec(n) is None]


def ready(data: Path, name: str) -> bool:
    return installed(data, name) and not libraries()


def status(data: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"missing_libraries": libraries()}
    for name, model in MODELS.items():
        root = folder(data, name)
        size = sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) if root.is_dir() else 0
        info = {}
        try:
            info = json.loads((root / "installed.json").read_text())
        except (OSError, ValueError):
            pass
        out[name] = {"installed": installed(data, name), "bytes": size, "repo": model.repo, "revision": info.get("revision", ""), "licence": model.licence}
    out["clip"]["light"] = (folder(data, "clip") / LIGHT).is_file()
    return out


def _get(url: str, timeout: float = 60):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=timeout)  # noqa: S310  a fixed https host


def _listing(repo: str, revision: str) -> tuple[str, dict[str, dict[str, Any]]]:
    """The revision's commit and its files with their sizes and hashes, from the Hugging Face API."""
    with _get(f"{HUB}/api/models/{repo}/revision/{revision}") as answer:
        commit = json.load(answer)["sha"]
    with _get(f"{HUB}/api/models/{repo}/tree/{commit}?recursive=true") as answer:
        entries = json.load(answer)
    return commit, {e["path"]: e for e in entries if e.get("type") == "file"}


def _matches(path: Path, entry: dict[str, Any]) -> bool:
    """The file has the hash the listing gives: the SHA-256 of a large (LFS) file, else the git blob hash."""
    lfs = entry.get("lfs") or {}
    if lfs.get("oid"):
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
        return digest.hexdigest() == lfs["oid"]
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() == entry.get("oid")  # noqa: S324  git's own blob hash


def install(data: Path, name: str, revision: str = "main", say=print) -> dict[str, Any]:  # noqa: T201  the ctl command's output
    model = MODELS[name]
    root = folder(data, name)
    commit, files = _listing(model.repo, revision)
    missing = [f for f in model.files if f not in files]
    if missing:
        raise RuntimeError(f"{model.repo} at {commit[:10]} has no {', '.join(missing)}")
    old = {}
    try:
        old = json.loads((root / "installed.json").read_text())
    except (OSError, ValueError):
        pass
    for path in model.files:
        entry, target = files[path], root / path
        if path == TEXT and (root / LIGHT).is_file() and old.get("revision") == commit:
            say(f"  {path}: already here (light copy)")
            continue
        if target.is_file() and _matches(target, entry):
            say(f"  {path}: already here")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        size = (entry.get("lfs") or {}).get("size") or entry.get("size") or 0
        say(f"  {path}: downloading {size / 1048576:.0f} MB")
        with _get(f"{HUB}/{model.repo}/resolve/{commit}/{path}", timeout=120) as answer, part.open("wb") as out:
            shutil.copyfileobj(answer, out, 1 << 20)
        if not _matches(part, entry):
            part.unlink(missing_ok=True)
            raise RuntimeError(f"{path} did not match its published hash; nothing was kept")
        os.replace(part, target)
        if path == TEXT:
            (root / LIGHT).unlink(missing_ok=True)  # an older light copy belongs to the old revision
    if name == "clip" and (root / TEXT).is_file():
        lighten(data, say)
    record = {"repo": model.repo, "revision": commit, "licence": model.licence}
    (root / "installed.json").write_text(json.dumps(record, indent=1))
    return record


def remove(data: Path, name: str) -> bool:
    root = folder(data, name)
    if not root.is_dir():
        return False
    shutil.rmtree(root)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="curodav-ctl apps captures ai", description="Captures' AI models")
    parser.add_argument("action", choices=("install", "remove", "status"))
    parser.add_argument("models", nargs="*", default=list(MODELS), help="clip, faces (default: both)")
    parser.add_argument("--data", help="Captures' data folder (default: <database folder>/apps/captures)")
    args = parser.parse_args(argv)
    if args.data:
        data = Path(args.data)
    else:
        from ....config import load_settings

        data = Path(load_settings().db_path).parent / "apps" / "captures"

    def say(text: str) -> None:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()

    wrong = [m for m in args.models if m not in MODELS]
    if wrong:
        say(f"Unknown model: {', '.join(wrong)} (clip, faces)")
        return 2
    if args.action == "status":
        say(json.dumps(status(data), indent=1))
        return 0
    for name in args.models:
        if args.action == "install":
            say(f"{name} ({MODELS[name].repo}, licence: {MODELS[name].licence})")
            record = install(data, name, say=say)
            say(f"  ready, revision {record['revision'][:10]}")
        else:
            say(f"{name}: {'removed' if remove(data, name) else 'was not installed'}")
    if args.action == "install" and libraries():
        say("Missing Python packages: " + ", ".join(libraries()) + " (the ctl command installs the 'ai' extra)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
