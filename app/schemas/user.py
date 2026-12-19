from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.user import UserRole


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    preferred_genre: str | None = None
    bio: str | None = None
    updated_at: datetime | None = None


class UserDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    username: str
    email: EmailStr
    role: UserRole
    created_at: datetime
    profile: UserProfileResponse | None = None


class UpdateProfileRequest(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_]+$")
    preferred_genre: str | None = Field(default=None, max_length=100)
    bio: str | None = Field(default=None, max_length=255)