"""Load starting users into the mock directory."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .directory import Directory, User


def seed_directory(directory: Directory, path: str | Path, now: datetime) -> int:
    users = json.loads(Path(path).read_text())
    for raw in users:
        user = User(raw["user_id"], raw["username"], raw["display_name"], raw["department"], raw["manager"])
        directory.add_user(user, raw["entitlements"], now)
    return len(users)
