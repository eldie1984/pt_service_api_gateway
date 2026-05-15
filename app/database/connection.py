import asyncpg
from asyncpg import Pool
from typing import Optional
import logging

logger = logging.getLogger(__name__)

class Database:
    pool: Optional[Pool] = None
    _database_url: Optional[str] = None

    @classmethod
    async def connect(cls, database_url: str) -> Pool:
        """Create database connection pool"""
        cls._database_url = database_url
        try:
            if cls.pool and not cls.pool._closed:
                await cls.pool.close()
            
            cls.pool = await asyncpg.create_pool(
                database_url,
                min_size=5,
                max_size=20,
                command_timeout=60
            )
            logger.info("Database connection pool created successfully")
            return cls.pool
        except Exception as e:
            logger.error(f"Failed to create database pool: {e}")
            raise

    @classmethod
    async def disconnect(cls):
        """Close database connection pool"""
        if cls.pool:
            await cls.pool.close()
            cls.pool = None
            logger.info("Database connection pool closed")

    @classmethod
    async def get_connection(cls):
        """Get a database connection from the pool, with auto-reconnect"""
        if not cls.pool or cls.pool._closed:
            if cls._database_url:
                logger.info("Database pool closed, attempting to reconnect...")
                await cls.connect(cls._database_url)
            else:
                raise RuntimeError("Database pool not initialized and no database URL available")
        return cls.pool

    @classmethod
    async def ensure_connected(cls):
        """Ensure database is connected, used for health checks"""
        try:
            if not cls.pool or cls.pool._closed:
                if cls._database_url:
                    await cls.connect(cls._database_url)
                else:
                    return False
            
            # Test connection
            async with cls.pool.acquire() as conn:
                await conn.fetchval("SELECT 1")
            return True
        except Exception as e:
            logger.error(f"Database health check failed: {e}")
            return False

async def init_db():
    """Initialize database connection"""
    from app.config import settings
    await Database.connect(settings.DATABASE_URL)

async def get_db():
    """Dependency to get database connection"""
    pool = await Database.get_connection()
    return pool
