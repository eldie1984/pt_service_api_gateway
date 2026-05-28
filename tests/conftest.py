import asyncio
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient
from testcontainers.postgres import PostgresContainer

from app.config import settings
from main import app


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def client():
    """Create a test client for the FastAPI app."""
    from unittest.mock import AsyncMock
    from app.database.connection import get_db
    from app.routers.auth import get_current_user

    # Mock the database dependency
    async def mock_get_db_override():
        mock_pool = AsyncMock()
        mock_conn = AsyncMock()
        mock_pool.acquire.return_value.__aenter__.return_value = mock_conn
        return mock_pool

    # Mock the current user dependency
    def mock_get_current_user_override():
        return {"id": 1, "username": "testuser", "email": "test@example.com"}

    # Override the dependencies
    app.dependency_overrides[get_db] = mock_get_db_override
    app.dependency_overrides[get_current_user] = mock_get_current_user_override

    try:
        yield TestClient(app)
    finally:
        # Clean up overrides
        app.dependency_overrides.clear()


@pytest.fixture
async def async_client():
    """Create an async test client for the FastAPI app."""
    from unittest.mock import AsyncMock
    from app.database.connection import get_db
    from app.routers.auth import get_current_user

    # Mock the database dependency
    async def mock_get_db_override():
        mock_pool = AsyncMock()
        mock_conn = AsyncMock()
        mock_pool.acquire.return_value.__aenter__.return_value = mock_conn
        return mock_pool

    # Mock the current user dependency
    def mock_get_current_user_override():
        return {"id": 1, "username": "testuser", "email": "test@example.com"}

    # Override the dependencies
    app.dependency_overrides[get_db] = mock_get_db_override
    app.dependency_overrides[get_current_user] = mock_get_current_user_override

    try:
        async with AsyncClient(app=app, base_url="http://test") as ac:
            yield ac
    finally:
        # Clean up overrides
        app.dependency_overrides.clear()


@pytest.fixture
def mock_settings():
    """Mock settings for testing."""
    with (
        patch.object(settings, "SECRET_KEY", "test-secret-key"),
        patch.object(settings, "ALGORITHM", "HS256"),
        patch.object(settings, "ACCESS_TOKEN_EXPIRE_MINUTES", 30),
        patch.object(settings, "ALLOWED_ORIGINS", ["http://localhost:3000"]),
    ):
        yield settings


@pytest.fixture
def test_user_data():
    """Sample user data for testing."""
    return {
        "id": "550e8400-e29b-41d4-a716-446655440000",
        "username": "testuser@example.com",
        "email": "testuser@example.com",
    }


@pytest.fixture
def valid_token(mock_settings):
    """Generate a valid JWT token for testing."""
    from joserfc import jwt
    from joserfc.jwk import OctKey

    expire = datetime.utcnow() + timedelta(minutes=30)
    to_encode = {"sub": "testuser@example.com", "exp": expire}
    jwt_key = OctKey.import_key(mock_settings.SECRET_KEY)
    return jwt.encode(to_encode, jwt_key, algorithms=[mock_settings.ALGORITHM])


@pytest.fixture
def expired_token(mock_settings):
    """Generate an expired JWT token for testing."""
    from joserfc import jwt
    from joserfc.jwk import OctKey

    expire = datetime.utcnow() - timedelta(minutes=30)
    to_encode = {"sub": "testuser@example.com", "exp": expire}
    jwt_key = OctKey.import_key(mock_settings.SECRET_KEY)
    return jwt.encode(to_encode, jwt_key, algorithms=[mock_settings.ALGORITHM])


@pytest.fixture
def mock_service_responses():
    """Mock responses for microservices."""
    return {
        "cryptocurrency": {
            "prices": {"bitcoin": {"price": 50000, "change": 2.5}},
            "portfolio": {"total_value": 100000, "change_24h": 5.2},
        },
        "portfolio": {
            "exchanges": [{"id": 1, "name": "Binance", "active": True}],
            "instruments": [{"id": 1, "symbol": "BTC", "name": "Bitcoin"}],
        },
        "agent": {
            "recommendations": [{"type": "buy", "confidence": 0.8}],
            "agents": [{"id": 1, "name": "Trading Bot", "status": "active"}],
        },
    }


@pytest.fixture(scope="session")
def postgres_container():
    """Start a PostgreSQL container for testing."""
    container = PostgresContainer(
        "postgres:15-alpine",
        username="testuser",
        password="testpass",
        dbname="test_api_gateway",
    )
    container.start()
    yield container
    container.stop()


@pytest.fixture
def database(postgres_container):
    """Provide database connection string from testcontainers."""
    db_url = postgres_container.get_connection_url()
    with patch.object(settings, "DATABASE_URL", db_url):
        yield db_url


@pytest.fixture
def auth_headers(valid_token):
    """Authorization headers with valid token."""
    return {"Authorization": f"Bearer {valid_token}"}


@pytest.fixture
def mock_redis():
    """Mock Redis connection."""
    with patch("redis.Redis") as mock_redis_class:
        mock_client = Mock()
        mock_redis_class.return_value = mock_client
        yield mock_client
