"""Writes Radicale's password file from RADICALE_USER / RADICALE_PASSWORD on every start, then runs Radicale.

Editing the password in .env and running `docker compose up -d` is all a password change takes."""

import os
import pathlib

import bcrypt

user = os.environ["RADICALE_USER"]
password = os.environ["RADICALE_PASSWORD"]
data = pathlib.Path("/data")
data.mkdir(parents=True, exist_ok=True)
(data / "users").write_text(f"{user}:{bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()}\n")
os.execvp("python", ["python", "-m", "radicale", "--config", "/etc/radicale/config"])
