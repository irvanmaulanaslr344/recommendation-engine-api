from collections.abc import Generator
import os
from urllib.parse import urlsplit, urlunsplit

from fastapi.testclient import TestClient
import pytest
import redis
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.cache.redis_client import redis_client
from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.database.base import Base
from app.database.session import get_db
from app.main import app as fastapi_app
import app.models 
from app.models.user import User, UserRole
from app.models.user_profile import UserProfile


def _build_test_db_url() -> str:
    # Bentuk URL database test terpisah agar data utama MovieLens tidak pernah tersentuh
    env_url = os.getenv("TEST_DATABASE_URL")
    if env_url:
        return env_url
    parsed = make_url(settings.database_url).set(database="recommendation_test_db")
    return parsed.render_as_string(hide_password=False)


def _build_test_redis_url() -> str:
    # Arahkan pengujian ke Redis DB index 1 agar terisolasi dari cache utama (DB 0)
    parts = urlsplit(settings.redis_url)
    return urlunsplit((parts.scheme, parts.netloc, "/1", parts.query, parts.fragment))


@pytest.fixture(scope="session")
def test_engine():
    # Buat skema seluruh tabel sekali per sesi pengujian di MySQL 8.4 test DB
    engine = create_engine(_build_test_db_url(), pool_pre_ping=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def isolated_redis():
    # Arahkan instance global redis_client ke Redis DB 1 selama seluruh sesi test
    original_client = redis_client._client
    test_client = redis.Redis.from_url(
        _build_test_redis_url(),
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    redis_client._client = test_client
    yield test_client
    try:
        test_client.flushdb()
        test_client.close()
    except redis.RedisError:
        pass
    redis_client._client = original_client


@pytest.fixture(scope="function")
def db_session(test_engine, isolated_redis) -> Generator[Session, None, None]:
    # Bersihkan seluruh tabel MySQL dan cache Redis DB 1 sebelum setiap kasus uji
    with test_engine.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(text(f"TRUNCATE TABLE `{table.name}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))

    try:
        isolated_redis.flushdb()
    except redis.RedisError:
        pass

    testing_session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    db = testing_session_local()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    # Override dependency get_db agar TestClient memakai sesi database test
    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    fastapi_app.dependency_overrides[get_db] = _override_get_db
    yield TestClient(fastapi_app)
    fastapi_app.dependency_overrides.clear()


@pytest.fixture
def create_user(db_session: Session):
    # Helper untuk membuat akun USER atau ADMIN beserta Authorization header Bearer
    def _factory(
        username: str,
        email: str,
        password: str = "StrongPass123!",
        role: UserRole = UserRole.USER,
        preferred_genre: str | None = None,
    ) -> tuple[User, dict[str, str]]:
        user = User(
            username=username,
            email=email.lower(),
            password_hash=hash_password(password),
            role=role,
        )
        user.profile = UserProfile(preferred_genre=preferred_genre)
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        token = create_access_token(user_id=user.user_id, role=user.role.value)
        return user, {"Authorization": f"Bearer {token}"}

    return _factory