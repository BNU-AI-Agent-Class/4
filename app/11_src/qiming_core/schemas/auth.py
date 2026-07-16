"""Authentication schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field, computed_field


class RegisterRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=6, max_length=200)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class AuthResponse(BaseModel):
    user_id: str
    username: str
    token: str
    role: str = "user"

    @computed_field
    @property
    def access_token(self) -> str:
        """Compatibility field for the original Vue frontend."""
        return self.token


class CurrentUser(BaseModel):
    user_id: str
    username: str
    role: str = "user"
