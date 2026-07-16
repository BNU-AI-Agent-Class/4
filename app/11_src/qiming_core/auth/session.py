"""Session helpers."""

from __future__ import annotations

import os

from qiming_core.schemas.auth import CurrentUser
from qiming_core.storage.user_store import UserStore


class SessionService:
    def __init__(self, user_store: UserStore | None = None):
        self.user_store = user_store or UserStore()

    def current_user(self, token: str) -> CurrentUser | None:
        session = self.user_store.get_session(token)
        if not session:
            return None
        user = self.user_store.get_user_by_id(str(session.get("user_id", "")))
        if not user:
            return None
        username = str(user["username"])
        bootstrap_admins = {
            item.strip().lower()
            for item in os.getenv("QIMING_ADMIN_USERNAMES", "").split(",")
            if item.strip()
        }
        role = "admin" if username.lower() in bootstrap_admins else str(user.get("role") or "user")
        return CurrentUser(user_id=str(user["user_id"]), username=username, role=role)

    def logout(self, token: str) -> bool:
        return self.user_store.delete_session(token)
