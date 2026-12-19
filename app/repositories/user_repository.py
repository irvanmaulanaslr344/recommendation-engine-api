from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.user import User
from app.models.user_profile import UserProfile


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, user_id: int) -> User | None:
        # Ambil user berdasarkan ID beserta profilnya dalam satu query eager load
        stmt = (
            select(User)
            .options(selectinload(User.profile))
            .where(User.user_id == user_id)
        )
        return self.db.scalar(stmt)

    def get_by_email(self, email: str) -> User | None:
        # Cari user berdasarkan alamat email
        stmt = select(User).where(User.email == email.lower())
        return self.db.scalar(stmt)

    def get_by_username(self, username: str) -> User | None:
        # Cari user berdasarkan username untuk validasi keunikan
        stmt = select(User).where(User.username == username)
        return self.db.scalar(stmt)

    def list_paginated(self, page: int, size: int) -> tuple[list[User], int]:
        # Ambil daftar user berhalaman beserta profilnya tanpa memicu query N+1
        total = int(self.db.scalar(select(func.count()).select_from(User)) or 0)
        offset = (page - 1) * size
        stmt = (
            select(User)
            .options(selectinload(User.profile))
            .order_by(User.user_id.asc())
            .offset(offset)
            .limit(size)
        )
        users = list(self.db.scalars(stmt).all())
        return users, total

    def create(
        self,
        username: str,
        email: str,
        password_hash: str,
        preferred_genre: str | None = None,
    ) -> User:
        # Tambahkan entitas User dan UserProfile awal dalam sesi transaksi aktif
        user = User(
            username=username,
            email=email.lower(),
            password_hash=password_hash,
        )
        user.profile = UserProfile(preferred_genre=preferred_genre)
        self.db.add(user)
        self.db.flush()
        return user

    def update_password(self, user: User, new_password_hash: str) -> User:
        # Perbarui hash password user pada sesi database aktif
        user.password_hash = new_password_hash
        self.db.flush()
        return user

    def delete(self, user: User) -> None:
        # Hapus entitas user beserta relasi cascade-nya pada sesi aktif
        self.db.delete(user)
        self.db.flush()