"""Authentication routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException

from app.dependencies import get_auth_service
from qiming_core.auth.service import AuthError, AuthService
from qiming_core.schemas.auth import AuthResponse, CurrentUser, LoginRequest, RegisterRequest


router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=AuthResponse)
async def register(req: RegisterRequest, auth_service: AuthService = Depends(get_auth_service)) -> AuthResponse:
    try:
        return auth_service.register(req.username, req.password)
    except AuthError as exc:
        if str(exc) == "username_exists":
            raise HTTPException(status_code=400, detail="用户名已存在") from exc
        if str(exc) == "password_too_short":
            raise HTTPException(status_code=400, detail="密码至少需要 6 位") from exc
        raise HTTPException(status_code=400, detail="注册失败") from exc


@router.post("/login", response_model=AuthResponse)
async def login(req: LoginRequest, auth_service: AuthService = Depends(get_auth_service)) -> AuthResponse:
    try:
        return auth_service.login(req.username, req.password)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail="用户名或密码错误") from exc


@router.get("/me", response_model=CurrentUser)
async def me(
    authorization: str | None = Header(default=None),
    auth_service: AuthService = Depends(get_auth_service),
) -> CurrentUser:
    token = ""
    if authorization:
        token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else authorization.strip()
    user = auth_service.current_user(token)
    if not user:
        raise HTTPException(status_code=401, detail="未登录或登录已过期")
    return user


@router.post("/logout")
async def logout(
    authorization: str | None = Header(default=None),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, bool]:
    token = ""
    if authorization:
        token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else authorization.strip()
    return {"ok": auth_service.logout(token)}
