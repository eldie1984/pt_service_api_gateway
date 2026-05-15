from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
import httpx
from typing import Dict, Any
import logging

from app.config import settings
from app.routers.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)

# Service URLs mapping
SERVICES = {
    "cryptocurrency": settings.CRYPTOCURRENCY_SERVICE_URL,
    "portfolio": settings.PORTFOLIO_SERVICE_URL,
    "transaction": settings.TRANSACTION_SERVICE_URL,
    "agent": settings.AGENT_ORCHESTRATOR_URL,
}

async def proxy_request(
    service: str,
    path: str,
    method: str,
    headers: Dict[str, str] = None,
    params: Dict[str, Any] = None,
    json_data: Dict[str, Any] = None,
    current_user: dict = None
):
    """Proxy request to microservice"""
    if service not in SERVICES:
        logger.warning(f"Service {service} not found")
        raise HTTPException(status_code=404, detail=f"Service {service} not found")

    service_url = SERVICES[service]
    url = f"{service_url}{path}"
    logger.debug(f"Proxying {method} request to {service} at {url}")

    # Prepare headers
    proxy_headers = {}
    if headers:
        # Filter out hop-by-hop headers
        proxy_headers = {k: v for k, v in headers.items()
                        if k.lower() not in ['host', 'connection', 'upgrade']}

    # Add user info to headers if authenticated
    if current_user:
        proxy_headers['X-User-ID'] = str(current_user['id'])
        proxy_headers['X-User-Name'] = current_user['username']
        logger.debug(f"Added auth headers for user: {current_user['username']}")

    try:
        logger.debug(f"Sending {method} request to {url} with params: {params}")
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.request(
                method=method,
                url=url,
                headers=proxy_headers,
                params=params,
                json=json_data
            )

        logger.debug(f"Response from {service}: {response.status_code}")

        # Create response with same status code and headers
        response_headers = {}
        for key, value in response.headers.items():
            if key.lower() not in ['content-encoding', 'transfer-encoding']:
                response_headers[key] = value

        return Response(
            content=response.content,
            status_code=response.status_code,
            headers=response_headers,
            media_type=response.headers.get('content-type')
        )

    except httpx.TimeoutException:
        logger.error(f"Timeout connecting to {service} at {url}")
        raise HTTPException(status_code=504, detail="Service timeout")
    except httpx.ConnectError as e:
        logger.error(f"Connection error to {service} at {url}: {e}")
        raise HTTPException(status_code=503, detail=f"Service {service} unavailable")
    except Exception as e:
        logger.error(f"Proxy error for {service}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error")

_PROXY_RESPONSES = {
    401: {"description": "Missing or invalid JWT token"},
    503: {"description": "Downstream service unavailable"},
    504: {"description": "Downstream service timed out (> 30 s)"},
}

# ---------------------------------------------------------------------------
# Cryptocurrency service
# ---------------------------------------------------------------------------

@router.get(
    "/cryptocurrency/prices",
    tags=["Proxy — Cryptocurrency"],
    summary="Get cryptocurrency prices",
    responses=_PROXY_RESPONSES,
)
async def get_crypto_prices(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Fetch current prices from the cryptocurrency service (`GET /api/prices`)."""
    return await proxy_request(
        service="cryptocurrency",
        path="/api/prices",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )


@router.get(
    "/cryptocurrency/{path:path}",
    tags=["Proxy — Cryptocurrency"],
    summary="Proxy GET to cryptocurrency service",
    responses=_PROXY_RESPONSES,
)
async def proxy_cryptocurrency_get(
    path: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Forward any GET request to `cryptocurrency-service` at `/api/{path}`."""
    return await proxy_request(
        service="cryptocurrency",
        path=f"/api/{path}",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )


@router.post(
    "/cryptocurrency/{path:path}",
    tags=["Proxy — Cryptocurrency"],
    summary="Proxy POST to cryptocurrency service",
    responses=_PROXY_RESPONSES,
)
async def proxy_cryptocurrency_post(
    path: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Forward any POST request to `cryptocurrency-service` at `/api/{path}`."""
    return await proxy_request(
        service="cryptocurrency",
        path=f"/api/{path}",
        method="POST",
        headers=dict(request.headers),
        json_data=await request.json(),
        current_user=current_user,
    )


# ---------------------------------------------------------------------------
# Portfolio service
# ---------------------------------------------------------------------------

@router.get(
    "/exchanges",
    tags=["Proxy — Portfolio"],
    summary="List all exchanges",
    responses=_PROXY_RESPONSES,
)
@router.get("/exchanges/", include_in_schema=False)
async def get_exchanges(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Return all exchanges from the portfolio service (`GET /exchanges/`)."""
    return await proxy_request(
        service="portfolio",
        path="/exchanges/",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )


@router.post(
    "/exchanges",
    tags=["Proxy — Portfolio"],
    summary="Create an exchange",
    responses=_PROXY_RESPONSES,
)
@router.post("/exchanges/", include_in_schema=False)
async def create_exchange(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Create a new exchange entry in the portfolio service (`POST /exchanges/`)."""
    return await proxy_request(
        service="portfolio",
        path="/exchanges/",
        method="POST",
        headers=dict(request.headers),
        json_data=await request.json(),
        current_user=current_user,
    )


@router.get(
    "/instruments",
    tags=["Proxy — Portfolio"],
    summary="List instruments",
    responses=_PROXY_RESPONSES,
)
@router.get("/instruments/", include_in_schema=False)
async def get_instruments(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """List all financial instruments from the portfolio service (`GET /instruments/`)."""
    return await proxy_request(
        service="portfolio",
        path="/instruments/",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )

@router.get(
    "/instruments/{instrument_id}",
    tags=["Proxy — Portfolio"],
    summary="Get instrument by ID",
    responses=_PROXY_RESPONSES,
)
async def get_instrument_by_id(
    instrument_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Get a specific financial instrument by ID from the portfolio service (`GET /instruments/{instrument_id}`)."""
    return await proxy_request(
        service="portfolio",
        path=f"/instruments/{instrument_id}",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )

@router.get(
    "/instruments/symbol/{symbol}",
    tags=["Proxy — Portfolio"],
    summary="Get instrument by symbol",
    responses=_PROXY_RESPONSES,
)
async def get_instrument_by_symbol(
    symbol: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Get a specific financial instrument by symbol from the portfolio service (`GET /instruments/symbol/{symbol}`)."""
    return await proxy_request(
        service="portfolio",
        path=f"/instruments/symbol/{symbol}",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )

@router.post(
    "/instruments",
    tags=["Proxy — Portfolio"],
    summary="Create an instrument",
    responses=_PROXY_RESPONSES,
)
async def create_instrument(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Create a new financial instrument in the portfolio service (`POST /instruments/`)."""
    return await proxy_request(
        service="portfolio",
        path="/instruments/",
        method="POST",
        headers=dict(request.headers),
        json_data=await request.json(),
        current_user=current_user,
    )

@router.get(
    "/portfolio/list",
    tags=["Proxy — Portfolio"],
    summary="List all portfolios",
    responses=_PROXY_RESPONSES,
)
async def get_portfolios(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Return all portfolios from the portfolio service (`GET /portfolios/`)."""
    return await proxy_request(
        service="portfolio",
        path="/portfolios/",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )
@router.post(
    "/portfolio/new",
    tags=["Proxy — Portfolio"],
    summary="New Portfolio",
    responses=_PROXY_RESPONSES,
)
async def new_portfolio(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Create a new Portfolio entry in the portfolio service (`POST /new/`)."""
    return await proxy_request(
        service="portfolio",
        path="/portfolios/",
        method="POST",
        headers=dict(request.headers),
        json_data=await request.json(),
        current_user=current_user,
    )

@router.get(
    "/portfolio/{path:path}",
    tags=["Proxy — Portfolio"],
    summary="Proxy GET to portfolio service",
    responses=_PROXY_RESPONSES,
)
async def proxy_portfolio_get(
    path: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Forward any GET request to `portfolio-service` at `/{path}`."""
    return await proxy_request(
        service="portfolio",
        path=f"/portfolios/{path}",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )


# ---------------------------------------------------------------------------
# Transaction service
# ---------------------------------------------------------------------------

@router.post(
    "/transactions",
    tags=["Proxy — Transaction"],
    summary="Create transaction",
    responses=_PROXY_RESPONSES,
)
async def create_transaction(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Create a new transaction in the transaction service (`POST /`)."""
    return await proxy_request(
        service="transaction",
        path="/transactions/add",
        method="POST",
        headers=dict(request.headers),
        json_data=await request.json(),
        current_user=current_user,
    )

@router.get(
    "/transactions/portfolio/{portfolio_id}",
    tags=["Proxy — Transaction"],
    summary="Get portfolio transactions",
    responses=_PROXY_RESPONSES,
)
async def get_portfolio_transactions(
    portfolio_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Get all transactions for a portfolio from the transaction service (`GET /portfolio/{portfolio_id}`)."""
    return await proxy_request(
        service="transaction",
        path=f"/transactions/portfolio/{portfolio_id}",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )


@router.get(
    "/transactions/orderbook/{instrument_id}",
    tags=["Proxy — Transaction"],
    summary="Get portfolio transactions",
    responses=_PROXY_RESPONSES,
)
async def get_orderbook_instrument(
    instrument_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Get all transactions for a portfolio from the transaction service (`GET /portfolio/{portfolio_id}`)."""
    return await proxy_request(
        service="transaction",
        path=f"/terminal/orderbook/{instrument_id}",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )

@router.get(
    "/quotes/{instrument_id}/history",
    tags=["Proxy — Transaction"],
    summary="Get portfolio transactions",
    responses=_PROXY_RESPONSES,
)
async def get_instrument_history(
    instrument_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Get all transactions for a portfolio from the transaction service (`GET /portfolio/{portfolio_id}`)."""
    return await proxy_request(
        service="transaction",
        path=f"/terminal/quotes/{instrument_id}/history",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )
@router.get(
    "/quotes/{instrument_id}",
    tags=["Proxy — Transaction"],
    summary="Get portfolio transactions",
    responses=_PROXY_RESPONSES,
)
async def get_instrument_quotes(
    instrument_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Get all transactions for a portfolio from the transaction service (`GET /portfolio/{portfolio_id}`)."""
    return await proxy_request(
        service="transaction",
        path=f"/terminal/quotes/{instrument_id}",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )

@router.get(
    "/brokers",
    tags=["Proxy — Portfolio"],
    summary="Get brokers",
    responses=_PROXY_RESPONSES,
)
async def get_brokers(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Get all brokers from the portfolio service (`GET /brokers`)."""
    return await proxy_request(
        service="portfolio",
        path="/brokers",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )

@router.post(
    "/brokers",
    tags=["Proxy — Portfolio"],
    summary="Get brokers",
    responses=_PROXY_RESPONSES,
)
async def set_brokers(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Create a new Broker entry in the portfolio service (`POST /brokers/`)."""
    return await proxy_request(
        service="portfolio",
        path="/brokers/",
        method="POST",
        headers=dict(request.headers),
        json_data=await request.json(),
        current_user=current_user,
    )


@router.post(
    "/portfolios/{path:path}",
    tags=["Proxy — Portfolio"],
    summary="Proxy POST to portfolio service",
    responses=_PROXY_RESPONSES,
)
async def proxy_portfolio_post(
    path: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Forward any POST request to `portfolio-service` at `/{path}`."""
    return await proxy_request(
        service="portfolio",
        path=f"/{path}",
        method="POST",
        headers=dict(request.headers),
        json_data=await request.json(),
        current_user=current_user,
    )


@router.put(
    "/portfolios/{path:path}",
    tags=["Proxy — Portfolio"],
    summary="Proxy PUT to portfolio service",
    responses=_PROXY_RESPONSES,
)
async def proxy_portfolio_put(
    path: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Forward any PUT request to `portfolio-service` at `/{path}`."""
    return await proxy_request(
        service="portfolio",
        path=f"/{path}",
        method="PUT",
        headers=dict(request.headers),
        json_data=await request.json(),
        current_user=current_user,
    )


@router.delete(
    "/portfolios/{path:path}",
    tags=["Proxy — Portfolio"],
    summary="Proxy DELETE to portfolio service",
    responses=_PROXY_RESPONSES,
)
async def proxy_portfolio_delete(
    path: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Forward any DELETE request to `portfolio-service` at `/{path}`."""
    return await proxy_request(
        service="portfolio",
        path=f"/{path}",
        method="DELETE",
        headers=dict(request.headers),
        current_user=current_user,
    )


# ---------------------------------------------------------------------------
# Agent orchestrator
# ---------------------------------------------------------------------------

@router.get(
    "/agent/{path:path}",
    tags=["Proxy — Agent"],
    summary="Proxy GET to agent orchestrator",
    responses=_PROXY_RESPONSES,
)
async def proxy_agent_get(
    path: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Forward any GET request to `agent-orchestrator` at `/api/{path}`."""
    return await proxy_request(
        service="agent",
        path=f"/api/{path}",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )
@router.get(
    "/agent/{path:path}",
    tags=["Proxy — Agent"],
    summary="Proxy GET to agent orchestrator",
    responses=_PROXY_RESPONSES,
)
async def proxy_agent_get(
    path: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Forward any GET request to `agent-orchestrator` at `/api/{path}`."""
    return await proxy_request(
        service="agent",
        path=f"/api/{path}",
        method="GET",
        headers=dict(request.headers),
        params=dict(request.query_params),
        current_user=current_user,
    )

@router.post(
    "/agent/analyze",
    tags=["Proxy — Agent"],
    summary="Proxy POST to agent orchestrator",
    responses=_PROXY_RESPONSES,
)
async def proxy_agent_analyze(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Forward any POST request to `agent-orchestrator` at `/api/{path}`."""
    return await proxy_request(
        service="agent",
        path="/agents/analyze",
        method="POST",
        headers=dict(request.headers),
        json_data=await request.json(),
        current_user=current_user,
    )