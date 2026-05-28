import logging
from contextlib import asynccontextmanager
from datetime import datetime

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi_cache import FastAPICache
from fastapi_cache.backends.redis import RedisBackend
from redis import asyncio as aioredis
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.config import settings
from app.database import init_db
from app.metrics import MetricsMiddleware, metrics_endpoint
from app.middleware.error_handler import setup_error_handlers
from app.routers import auth, proxy

# Configure logging
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# Rate limiter
limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    redis = aioredis.from_url(
        settings.REDIS_URL, encoding="utf8", decode_responses=True
    )

    # Initialize the global cache layer
    FastAPICache.init(RedisBackend(redis), prefix="fastapi-cache")
    yield


_DESCRIPTION = """
## Portfolio Tracker API Gateway

Central entry point for all Portfolio Tracker microservices.

### Authentication
All `/api/*` routes (except `/api/auth/*`) require a **Bearer JWT token**.

Obtain a token via `POST /api/auth/login`, then pass it as:
```
Authorization: Bearer <token>
```

### Downstream Services
The gateway proxies requests to three internal services:

| Prefix | Service | Default port |
|--------|---------|-------------|
| `/api/cryptocurrency/` | Cryptocurrency price data | 3005 |
| `/api/portfolio/` | Portfolio holdings & exchanges | 3002 |
| `/api/agent/` | AI agent orchestrator | 3003 |

### Rate Limiting
All endpoints are limited to **60 requests / minute** per IP address.

### Error Envelope
All errors follow a consistent shape:
```json
{
  "error": "Human-readable message",
  "status": 404,
  "path": "/api/...",
  "timestamp": 1715000000.0
}
```
"""

app = FastAPI(
    title="Portfolio Tracker API Gateway",
    description=_DESCRIPTION,
    version="2.0.0",
    lifespan=lifespan,
    contact={
        "name": "Portfolio Tracker",
        "email": "eldie1984@gmail.com",
    },
    license_info={"name": "MIT"},
    openapi_tags=[
        {
            "name": "Health",
            "description": "Liveness and readiness probes.",
        },
        {
            "name": "Authentication",
            "description": (
                "Register, login, and validate JWT tokens. "
                "**Note:** registration and login are currently demo stubs — "
                "they accept any credentials and return mock user data."
            ),
        },
        {
            "name": "Proxy — Cryptocurrency",
            "description": "Forward requests to **cryptocurrency-service** (port 3005).",
        },
        {
            "name": "Proxy — Portfolio",
            "description": "Forward requests to **portfolio-service** (port 3002).",
        },
        {
            "name": "Proxy — Transaction",
            "description": "Forward requests to **transaction-service** (port 3004).",
        },
        {
            "name": "Proxy — Agent",
            "description": "Forward requests to **agent-orchestrator** (port 3003).",
        },
        {
            "name": "Metrics",
            "description": "Prometheus-compatible metrics scrape endpoint.",
        },
    ],
)

# Rate limiting
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Security middleware
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["*"],  # Configure based on your environment
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Setup error handlers
setup_error_handlers(app)

# Add metrics middleware
app.add_middleware(MetricsMiddleware)


# Health check
@app.get(
    "/health",
    tags=["Health"],
    summary="Health check",
    response_description="Service liveness status",
    responses={
        200: {
            "description": "Service is healthy",
            "content": {
                "application/json": {
                    "example": {
                        "status": "ok",
                        "service": "api-gateway",
                        "timestamp": "2024-01-01T00:00:00",
                        "version": "2.0.0",
                    }
                }
            },
        }
    },
)
@limiter.limit("60/minute")
async def health_check(request: Request):
    """Returns liveness status, service name, UTC timestamp, and version."""
    return {
        "status": "ok",
        "service": "api-gateway",
        "timestamp": datetime.utcnow().isoformat(),
        "version": "2.0.0",
    }


@app.options("/health", include_in_schema=False)
async def health_options():
    """CORS preflight for health endpoint."""
    return {}


@app.get(
    "/metrics",
    tags=["Metrics"],
    summary="Prometheus metrics",
    response_description="Prometheus text-format metrics",
    responses={
        200: {
            "description": "Prometheus metrics in text exposition format",
            "content": {"text/plain": {}},
        }
    },
)
async def metrics():
    """Scrape endpoint for Prometheus. Returns counters, histograms, and gauges for HTTP traffic, proxy calls, auth events, and DB connections."""
    return await metrics_endpoint()


# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(
    proxy.router,
    prefix="/api",
    # Tags are declared per-route in proxy.py for finer grouping
)

if __name__ == "__main__":
    log_level = "debug" if settings.DEBUG else "info"
    logger.info(
        f"Starting API Gateway on port {settings.PORT} with log level: {log_level}"
    )
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=settings.PORT,
        reload=settings.DEBUG,
        log_level=log_level,
    )
