"""FastAPI dependencies."""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status

from qiming_core.auth.service import AuthService
from qiming_core.chat.service import ChatService, OpenRouterChatModelClient
from qiming_core.schemas.auth import CurrentUser


def get_auth_service() -> AuthService:
    return AuthService()


def get_chat_service() -> ChatService:
    return ChatService(model_client=OpenRouterChatModelClient())


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        return ""
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return authorization.strip()


def get_current_user(
    authorization: str | None = Header(default=None),
    auth_service: AuthService = Depends(get_auth_service),
) -> CurrentUser:
    token = _extract_bearer_token(authorization)
    user = auth_service.current_user(token)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录或登录已过期")
    return user


def get_current_admin(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return current_user
