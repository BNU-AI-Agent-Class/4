"""Local user and session storage."""

from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.storage.file_store import FileStore
from qiming_core.utils.ids import new_id
from qiming_core.utils.time import china_now, iso_now, parse_datetime


class UserStore:
    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or get_project_paths()
        self.file_store = FileStore()

    @property
    def users_path(self):
        return self.paths.users_root / "users.json"

    @property
    def sessions_path(self):
        return self.paths.users_root / "sessions.json"

    def _read_users_doc(self) -> dict[str, Any]:
        return self.file_store.read_json(self.users_path, {"users": []})

    def _write_users_doc(self, doc: dict[str, Any]) -> None:
        self.file_store.write_json(self.users_path, doc)

    def _read_sessions_doc(self) -> dict[str, Any]:
        return self.file_store.read_json(self.sessions_path, {"sessions": []})

    def _write_sessions_doc(self, doc: dict[str, Any]) -> None:
        self.file_store.write_json(self.sessions_path, doc)

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        normalized = username.strip().lower()
        for user in self._read_users_doc().get("users", []):
            if str(user.get("username", "")).lower() == normalized:
                return user
        return None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        for user in self._read_users_doc().get("users", []):
            if user.get("user_id") == user_id:
                return user
        return None

    def list_users(self) -> list[dict[str, Any]]:
        return list(self._read_users_doc().get("users", []))

    def create_user(self, username: str, password_hash: str) -> dict[str, Any]:
        username = username.strip()
        if not username:
            raise ValueError("username_required")

        created: dict[str, Any] = {}

        def _updater(doc: dict[str, Any]) -> dict[str, Any]:
            nonlocal created
            normalized = username.lower()
            if any(str(user.get("username", "")).lower() == normalized for user in doc.get("users", [])):
                raise ValueError("username_exists")
            created = {
                "user_id": new_id("usr"),
                "username": username,
                "password_hash": password_hash,
                "created_at": iso_now(),
                "last_login_at": None,
                "role": "user",
            }
            doc.setdefault("users", []).append(created)
            return doc

        self.file_store.update_json(self.users_path, {"users": []}, _updater)
        user = created
        return user

    def update_user(self, user_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {"role", "password_hash", "username", "disabled"}
        changes = {key: value for key, value in patch.items() if key in allowed}
        updated: dict[str, Any] | None = None

        def _updater(doc: dict[str, Any]) -> dict[str, Any]:
            nonlocal updated
            for user in doc.get("users", []):
                if str(user.get("user_id")) == user_id:
                    user.update(changes)
                    user["updated_at"] = iso_now()
                    updated = dict(user)
                    break
            return doc

        self.file_store.update_json(self.users_path, {"users": []}, _updater)
        return updated

    def touch_login(self, user_id: str) -> None:
        def _updater(doc: dict[str, Any]) -> dict[str, Any]:
            for user in doc.get("users", []):
                if user.get("user_id") == user_id:
                    user["last_login_at"] = iso_now()
                    break
            return doc

        self.file_store.update_json(self.users_path, {"users": []}, _updater)

    def create_session(self, user_id: str, username: str, days: int = 30) -> dict[str, Any]:
        now = china_now()
        session = {
            "token": "tok_" + secrets.token_urlsafe(32),
            "user_id": user_id,
            "username": username,
            "created_at": now.isoformat(),
            "expires_at": (now + timedelta(days=days)).isoformat(),
        }

        def _updater(doc: dict[str, Any]) -> dict[str, Any]:
            doc.setdefault("sessions", []).append(session)
            return doc

        self.file_store.update_json(self.sessions_path, {"sessions": []}, _updater)
        return session

    def get_session(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        now = china_now()
        for session in self._read_sessions_doc().get("sessions", []):
            if session.get("token") != token:
                continue
            expires = parse_datetime(session.get("expires_at"))
            if expires and expires < now:
                return None
            return session
        return None

    def delete_session(self, token: str) -> bool:
        deleted = False

        def _updater(doc: dict[str, Any]) -> dict[str, Any]:
            nonlocal deleted
            sessions = doc.get("sessions", [])
            filtered = [item for item in sessions if item.get("token") != token]
            deleted = len(filtered) != len(sessions)
            doc["sessions"] = filtered
            return doc

        self.file_store.update_json(self.sessions_path, {"sessions": []}, _updater)
        return deleted
