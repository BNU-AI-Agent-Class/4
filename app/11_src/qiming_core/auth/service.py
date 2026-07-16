"""Local authentication service."""

from __future__ import annotations

import argparse

from qiming_core.auth.password import hash_password, verify_password
from qiming_core.auth.session import SessionService
from qiming_core.schemas.auth import AuthResponse, CurrentUser
from qiming_core.storage.conversation_store import ConversationStore
from qiming_core.storage.user_store import UserStore


class AuthError(Exception):
    pass


class AuthService:
    def __init__(
        self,
        user_store: UserStore | None = None,
        conversation_store: ConversationStore | None = None,
    ):
        self.user_store = user_store or UserStore()
        self.conversation_store = conversation_store or ConversationStore()
        self.session_service = SessionService(self.user_store)

    def register(self, username: str, password: str) -> AuthResponse:
        if len(password) < 6:
            raise AuthError("password_too_short")
        try:
            user = self.user_store.create_user(username=username, password_hash=hash_password(password))
        except ValueError as exc:
            raise AuthError(str(exc)) from exc
        self.conversation_store.ensure_user_dirs(str(user["user_id"]))
        session = self.user_store.create_session(str(user["user_id"]), str(user["username"]))
        return AuthResponse(
            user_id=str(user["user_id"]),
            username=str(user["username"]),
            token=str(session["token"]),
            role=str(user.get("role") or "user"),
        )

    def login(self, username: str, password: str) -> AuthResponse:
        user = self.user_store.get_user_by_username(username)
        if not user or not verify_password(password, str(user.get("password_hash", ""))):
            raise AuthError("invalid_credentials")
        self.user_store.touch_login(str(user["user_id"]))
        session = self.user_store.create_session(str(user["user_id"]), str(user["username"]))
        current = self.session_service.current_user(str(session["token"]))
        return AuthResponse(
            user_id=str(user["user_id"]),
            username=str(user["username"]),
            token=str(session["token"]),
            role=current.role if current else str(user.get("role") or "user"),
        )

    def current_user(self, token: str) -> CurrentUser | None:
        return self.session_service.current_user(token)

    def logout(self, token: str) -> bool:
        return self.session_service.logout(token)


def main() -> None:
    parser = argparse.ArgumentParser(description="Demo local auth flow.")
    parser.add_argument("--username", default="demo_auth")
    parser.add_argument("--password", default="change-me")
    args = parser.parse_args()

    service = AuthService()
    try:
        auth = service.register(args.username, args.password)
        print("registered=true")
    except AuthError as exc:
        if str(exc) != "username_exists":
            raise
        auth = service.login(args.username, args.password)
        print("registered=false")
    print(f"user_id={auth.user_id}")
    print(f"username={auth.username}")
    print(f"token_prefix={auth.token[:12]}")
    current = service.current_user(auth.token)
    print(f"current_user={current.username if current else None}")


if __name__ == "__main__":
    main()
