"""Runs a throwaway Curodav with the clock moved ahead, to prove a server left a year without updates still works.

    ./time_travel.sh                      the usual dates: tomorrow, half a year, New Year's Eve 2027 and the first minutes of 2028,
                                          the leap day 2028-02-29, a year and a month ahead
    ./time_travel.sh --at "2028-01-01 00:05"   only that moment (any number of --at)
    ./time_travel.sh --soak 6             a year in six hours: the clock runs 1440 times faster (a day a minute) while the
                                          background jobs keep their real pace, so every minute is a new day for them

Each run seeds a database with today's real date (data made now), then starts the app under libfaketime 0.9.12 or newer
on a port from 8190, opens every page and every GET of /api/v1 that needs no id, lets the background jobs run (start backup, reminders,
the nightly care) and fails on any answer of 500 or more, any error in the app's log, or a background job that stopped
(/health?deep=1). It never touches ~/.curodav, port 8000 or a running server: everything lives in /tmp/curodav-time-travel/.
Only wall-clock time is faked (FAKETIME_DONT_FAKE_MONOTONIC=1): Python's timed waits hang when the monotonic clock is faked too.
libfaketime 0.9.10 (Debian 13, Ubuntu 24.04) breaks Python 3.13's time.sleep; Arch's libfaketime is new enough, elsewhere build it:
git clone --branch v0.9.12 https://github.com/wolfcw/libfaketime && make -C libfaketime, then FAKETIME_LIB=$PWD/libfaketime/src/libfaketime.so.1.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

WEBAPP = Path(__file__).resolve().parents[1]
ROOT = Path("/tmp/curodav-time-travel")
ERROR_LINE = re.compile(r"Traceback|\bERROR\b|\bCRITICAL\b|Unhandled error|exception", re.IGNORECASE)
IGNORED_ERRORS = re.compile(r"Not enough free disk to compact|could not be reached|Name or service not known|Temporary failure in name resolution|"
                            r"nodename nor servname|Network is unreachable|getaddrinfo failed|timed out|Connection refused|ProxyError|Tunnel connection failed", re.IGNORECASE)


# The apps beside the hub (Captures) reach it with tokens that live minutes: at 1440 times the speed they end before the call does,
# so the soak leaves them out (the moments above still open them at the normal pace).
SOAK_SKIP = ("/captures", "/api/v1/captures")


def default_moments(now: datetime) -> list[str]:
    return [(now + timedelta(days=1)).strftime("%Y-%m-%d %H:%M"), (now + timedelta(days=182)).strftime("%Y-%m-%d 09:30"),
            f"{now.year + 1}-12-31 23:55", f"{now.year + 2}-01-01 00:05", f"{_leap_year(now.year + 1)}-02-29 12:00",
            (now + timedelta(days=400)).strftime("%Y-%m-%d 04:10")]


def _leap_year(year: int) -> int:
    while not (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)):
        year += 1
    return year


LIB_PLACES = ("/usr/lib/faketime/libfaketime.so.1", "/usr/lib/x86_64-linux-gnu/faketime/libfaketime.so.1", "/usr/local/lib/faketime/libfaketime.so.1",
              "/usr/lib64/faketime/libfaketime.so.1")


def faketime_lib() -> str | None:
    """A libfaketime that works with this Python: its sleeps and timed waits return and the clock reads the moment asked for."""
    for lib in [os.environ.get("FAKETIME_LIB", ""), *LIB_PLACES]:
        if not lib or not Path(lib).exists():
            continue
        env = {**os.environ, "LD_PRELOAD": lib, "FAKETIME": "@2030-01-01 00:00:00", "FAKETIME_DONT_FAKE_MONOTONIC": "1"}
        probe = "import time, threading; time.sleep(0.05); threading.Event().wait(0.05); print(time.strftime('%Y'))"
        try:
            done = subprocess.run([sys.executable, "-c", probe], env=env, capture_output=True, text=True, timeout=10)
        except subprocess.TimeoutExpired:
            continue
        if done.returncode == 0 and done.stdout.strip() == "2030":
            return lib
    return None


def _free_port(start: int = 8190) -> int:
    port = start
    while True:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0 and port != 8000:
                return port
        port += 1


def _env(data: Path, port: int) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CC_", "CURODAV_"))}
    env.update({"CC_DB_PATH": str(data / "curodav.sqlite"), "CC_SKIP_AUTH": "1", "CC_DEPLOY_MODE": "local", "CC_MACHINE_SYNCTHING": "off",
                "CURODAV_PORT": str(port), "CURODAV_HUB_URL": f"http://127.0.0.1:{port}", "HOME": str(data / "home"),
                "CC_MODULES": "notebook,library,pineart,finance,academic,teaching,captures,accounts,texign", "PYTHONPATH": str(WEBAPP)})
    return env


def seed(base: Path) -> Path:
    """One seeded database with today's real date, copied for every run."""
    db_path = base / "seed" / "curodav.sqlite"
    if not db_path.exists():
        db_path.parent.mkdir(parents=True, exist_ok=True)
        env = _env(db_path.parent, 0)
        env["PYTHONPATH"] = str(WEBAPP / "src")
        subprocess.run([sys.executable, str(WEBAPP / "scripts" / "seed_preview.py"), str(db_path)], cwd=WEBAPP, env=env, check=True)
    return db_path


def token(db_path: Path) -> str:
    sys.path.insert(0, str(WEBAPP))
    from src import access_tokens, db

    with db.connect(db_path) as conn:
        return access_tokens.create_personal_token(conn, "Time travel", " ".join(access_tokens.SCOPES))[1]


def _get(url: str, bearer: str = "", timeout: float = 60) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {bearer}"} if bearer else {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:  # noqa: S310  the loopback address of the throwaway app
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except Exception:  # noqa: BLE001  no answer at all
        return 0, b""


def pages() -> list[str]:
    spec = importlib.util.spec_from_file_location("measure", WEBAPP / "scripts" / "measure.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    extra = ["/calendar?view=week", "/calendar?view=month", "/calendar?view=year", "/notebook/journal", "/habits?view=year", "/finance/stats"]
    return list(dict.fromkeys([*module.PAGES, *extra]))


def api_gets() -> list[str]:
    document = json.loads((WEBAPP / "api" / "openapi.json").read_text(encoding="utf-8"))
    return sorted(p for p, methods in document["paths"].items() if "get" in methods and "{" not in p)


class Run:
    def __init__(self, name: str, moment: str, speed: int, keep: bool, lib: str) -> None:
        self.name, self.moment, self.speed, self.keep, self.lib = name, moment, speed, keep, lib
        self.data = ROOT / name
        self.port = _free_port()
        self.process: subprocess.Popen | None = None
        self.log = self.data / "app.log"

    def start(self, seeded: Path) -> str:
        shutil.rmtree(self.data, ignore_errors=True)
        (self.data / "home").mkdir(parents=True)
        shutil.copy2(seeded, self.data / "curodav.sqlite")
        bearer = token(self.data / "curodav.sqlite")
        moment = self.moment if self.moment.count(":") == 2 else self.moment + ":00"  # libfaketime wants the seconds
        spec = f"@{moment}" + (f" x{self.speed}" if self.speed > 1 else "")
        env = _env(self.data, self.port)
        # nothing leaves the machine: every outside service is unreachable, as one that closed during the year would be
        env.update({"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9",
                    "https_proxy": "http://127.0.0.1:9", "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"})
        env.update({"LD_PRELOAD": self.lib, "FAKETIME": spec, "FAKETIME_DONT_FAKE_MONOTONIC": "1", "FAKETIME_NO_CACHE": "1",
                    "TZ": os.environ.get("TZ", "Europe/Bucharest")})
        command = [sys.executable, "-m", "uvicorn", "src.main:app", "--host", "127.0.0.1", "--port", str(self.port)]
        self.process = subprocess.Popen(command, cwd=WEBAPP, env=env, stdout=open(self.log, "wb"), stderr=subprocess.STDOUT)
        for _ in range(240):
            if _get(f"http://127.0.0.1:{self.port}/health", timeout=2)[0] == 200:
                return bearer
            if self.process.poll() is not None:
                break
            time.sleep(0.5)
        raise RuntimeError(f"{self.name}: the app did not start; see {self.log}")

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.process.kill()
        if not self.keep:
            shutil.rmtree(self.data, ignore_errors=True)

    def crawl(self, bearer: str, skip: tuple[str, ...] = ()) -> list[str]:
        bad = []
        base = f"http://127.0.0.1:{self.port}"
        for page in pages():
            if page.startswith(skip):
                continue
            code, _ = _get(base + page)
            if code == 0 or code >= 500:
                bad.append(f"page {page}: HTTP {code}")
        for path in api_gets():
            if path.startswith(skip):
                continue
            code, _ = _get(base + path, bearer)
            if code == 0 or code >= 500:
                bad.append(f"api {path}: HTTP {code}")
        return bad

    def jobs(self) -> tuple[int, dict]:
        code, body = _get(f"http://127.0.0.1:{self.port}/health?deep=1")
        try:
            return code, json.loads(body or b"{}")
        except ValueError:
            return code, {}

    def log_errors(self) -> list[str]:
        text = self.log.read_text(encoding="utf-8", errors="replace") if self.log.exists() else ""
        found = []
        for line in text.splitlines():
            if (ERROR_LINE.search(line) or "stopped by itself" in line) and not IGNORED_ERRORS.search(line):
                found.append(line.strip()[:240])
        return list(dict.fromkeys(found))


def one_moment(moment: str, seeded: Path, settle: float, keep: bool, lib: str) -> list[str]:
    run = Run("at-" + re.sub(r"[^0-9]", "", moment), moment, 1, keep, lib)
    problems: list[str] = []
    try:
        bearer = run.start(seeded)
        problems += run.crawl(bearer)
        time.sleep(settle)  # the start backup, a reminder tick or two and the nightly care (30 s after start)
        problems += run.crawl(bearer)  # again, after the background jobs changed things
        code, health = run.jobs()
        if code != 200:
            problems.append(f"background jobs stopped: {health.get('stopped')}")
        for job in ("reminders", "backups", "nightly care"):
            if job not in (health.get("jobs") or {}):
                problems.append(f"background job never ran: {job}")
        if "Nightly care of the database" not in run.log.read_text(encoding="utf-8", errors="replace"):
            problems.append("the nightly care did not run")
        problems += [f"log: {line}" for line in run.log_errors()]
    except Exception as exc:  # noqa: BLE001  reported like any other problem
        problems.append(str(exc))
    finally:
        run.stop()
    return problems


def soak(hours: float, speed: int, seeded: Path, keep: bool, lib: str) -> list[str]:
    start = datetime.now().strftime("%Y-%m-%d %H:%M")
    run = Run("soak", start, speed, keep, lib)
    problems: list[str] = []
    try:
        bearer = run.start(seeded)
        until = time.monotonic() + hours * 3600
        last_crawl = 0.0
        sizes = []
        while time.monotonic() < until:
            time.sleep(30)
            code, health = run.jobs()
            if code != 200:
                problems.append(f"{datetime.now()}: background jobs stopped: {health.get('stopped')}")
            if time.monotonic() - last_crawl > 600:
                last_crawl = time.monotonic()
                problems += [f"{datetime.now()}: {p}" for p in run.crawl(bearer, SOAK_SKIP)]
                size = sum(f.stat().st_size for f in run.data.rglob("*") if f.is_file())
                sizes.append(size)
                print(f"  {datetime.now():%H:%M} data folder {size / 1e6:.1f} MB, {len(problems)} problems so far", flush=True)
        problems += [f"log: {line}" for line in run.log_errors() if "/captures" not in line]
        if len(sizes) > 2 and sizes[-1] > 4 * max(sizes[1], 1):
            problems.append(f"the data folder grew from {sizes[1] / 1e6:.1f} MB to {sizes[-1] / 1e6:.1f} MB over the soak")
    except Exception as exc:  # noqa: BLE001
        problems.append(str(exc))
    finally:
        run.stop()
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--at", action="append", help="a moment, like '2028-01-01 00:05' (local time); repeatable")
    parser.add_argument("--soak", type=float, default=0, help="hours of fast-running clock instead of the moments")
    parser.add_argument("--speed", type=int, default=1440, help="how much faster the clock runs in --soak (1440: a day a minute)")
    parser.add_argument("--settle", type=float, default=75, help="seconds the background jobs get at each moment")
    parser.add_argument("--keep", action="store_true", help="keep the data folders and logs in /tmp/curodav-time-travel")
    args = parser.parse_args()
    lib = faketime_lib()
    if lib is None:
        print("A libfaketime of 0.9.12 or newer is needed (pacman -S libfaketime on Arch; elsewhere see the top of scripts/time_travel.py)",
              file=sys.stderr)
        return 2
    ROOT.mkdir(parents=True, exist_ok=True)
    seeded = seed(ROOT)
    failed = 0
    if args.soak:
        print(f"Soak: {args.soak} h at x{args.speed} (about {args.soak * args.speed / 24:.0f} days of clock)")
        problems = soak(args.soak, args.speed, seeded, args.keep, lib)
        print("\n".join(f"  ! {p}" for p in problems) or "  ok")
        failed = bool(problems)
    else:
        for moment in args.at or default_moments(datetime.now()):
            print(f"At {moment}:", flush=True)
            problems = one_moment(moment, seeded, args.settle, args.keep, lib)
            print("\n".join(f"  ! {p}" for p in problems) or "  ok", flush=True)
            failed += bool(problems)
    if not args.keep:
        shutil.rmtree(ROOT, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
