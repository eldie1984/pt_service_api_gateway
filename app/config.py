from pydantic_settings import BaseSettings
from typing import List, Optional
import os

class Settings(BaseSettings):
    # Server
    PORT: int = 3001
    DEBUG: bool = False
    
    # CORS
    ALLOWED_ORIGINS: List[str] = ["http://localhost:3000", "http://localhost:3001"]
    
    # Database
    DATABASE_URL: str = "postgresql://user:password@localhost:5432/portfolio_tracker"
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379"
    
    # JWT
    SECRET_KEY: str = "your-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    
    # Microservice URLs
    CRYPTOCURRENCY_SERVICE_URL: str = "http://crypto-service:3005"
    TRANSACTION_SERVICE_URL: str = "http://transaction-service:3003"
    PORTFOLIO_SERVICE_URL: str = "http://portfolio-service:3002"
    AGENT_ORCHESTRATOR_URL: str = "http://agent-service:3004"
    
    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = 60
    
    # Optional API keys (for external services)
    BINANCE_API_KEY: Optional[str] = None
    COINBASE_API_KEY: Optional[str] = None
    
    class Config:
        env_file = ".env"

settings = Settings()
