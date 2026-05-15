from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from datetime import datetime, timedelta
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr, Field
import asyncpg
import bcrypt
import hashlib
import logging

from app.config import settings
from app.database.connection import get_db

router = APIRouter()
security = HTTPBearer()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------

class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, examples=["johndoe"])
    email: str = Field(..., examples=["john@example.com"])
    password: str = Field(..., min_length=8, examples=["s3cr3tP@ss"])

    model_config = {"json_schema_extra": {"example": {"username": "johndoe", "email": "john@example.com", "password": "s3cr3tP@ss"}}}


class UserLogin(BaseModel):
    email: str = Field(..., examples=["john@example.com"])
    password: str = Field(..., examples=["s3cr3tP@ss"])

    model_config = {"json_schema_extra": {"example": {"email": "john@example.com", "password": "s3cr3tP@ss"}}}


class Token(BaseModel):
    access_token: str = Field(..., description="JWT Bearer token")
    token_type: str = Field(default="bearer")


class UserData(BaseModel):
    id: str
    email: str
    firstName: str
    lastName: str


class LoginResponse(BaseModel):
    success: bool
    data: dict = Field(
        ...,
        examples=[{
            "user": {"id": "1", "email": "john@example.com", "firstName": "John", "lastName": "Doe"},
            "token": "<jwt>",
        }],
    )


class TokenValidation(BaseModel):
    valid: bool
    user: UserData | None = None


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    created_at: datetime

import bcrypt
import hashlib

def hash_password(password: str):
    try:
        # 1. Create a SHA-256 hash of password
        # This turns any length password into a 32-byte hash
        password_hash = hashlib.sha256(password.encode()).digest()
        
        # 2. Bcrypt the SHA-256 hash
        salt = bcrypt.gensalt()
        return bcrypt.hashpw(password_hash, salt).decode('utf-8')
    except Exception as e:
        import logging
        logging.error(f"Password hashing error: {str(e)}")
        raise Exception(f"Password hashing failed: {str(e)}")

def check_password(password: str, hashed_pw: bytes):
    password_hash = hashlib.sha256(password.encode()).digest()
    return bcrypt.checkpw(password_hash, hashed_pw)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    # bcrypt has a 72-byte limit, truncate if necessary
    # Convert string hash to bytes for bcrypt comparison
    return check_password(plain_password, hashed_password.encode('utf-8'))

def get_password_hash(password: str) -> str:
    # bcrypt has a 72-byte limit, truncate if necessary
    return hash_password(password)

def create_access_token(data: dict, expires_delta: timedelta = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security), db=Depends(get_db)):
    logger.debug("Validating JWT token")
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(credentials.credentials, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            logger.warning("Token validation failed: no email in payload")
            raise credentials_exception
        logger.debug(f"Token validated for user: {email}")
    except JWTError as e:
        logger.warning(f"JWT validation failed: {e}")
        raise credentials_exception

    # Fetch user from database
    user = await db.fetchrow(
        "SELECT id, username, email FROM portfolio_service.users WHERE email = $1",
        email
    )
    if user is None:
        logger.warning(f"User not found in database: {email}")
        raise credentials_exception
    logger.debug(f"User authenticated: {email}")
    return dict(user)

@router.post(
    "/register",
    response_model=LoginResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user",
    responses={
        201: {"description": "User created successfully"},
        409: {"description": "Email already registered"},
        422: {"description": "Validation error"},
    },
)
async def register(user: UserCreate, db=Depends(get_db)):
    """
    Create a new user account.

    - **username**: 3–50 characters
    - **email**: must be a valid email address
    - **password**: minimum 8 characters
    """
    # Check if user already exists
    existing_user = await db.fetchrow(
        "SELECT id FROM portfolio_service.users WHERE email = $1 OR username = $2",
        user.email, user.username
    )
        
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or username already registered"
            )
        
    # Hash password and create user
    hashed_password = get_password_hash(user.password)
    max_retries = 3
    for attempt in range(max_retries):
        try:
            async with db.acquire() as connection:
                result = await connection.fetchrow(
                """
                INSERT INTO portfolio_service.users (username, email, password_hash,created_at)
                VALUES ($1, $2, $3, $4)
                RETURNING id, username, email, created_at
                """,
                user.username, user.email, hashed_password, datetime.utcnow()
            )
        except Exception as e:
            import logging
            logging.error(f"Database error in register: {str(e)}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to create user: {str(e)}"
                )
    
    # Generate JWT token
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.email}, expires_delta=access_token_expires
    )

    return {
        "success": True,
        "data": {
            "user": {
                "id": str(new_user["id"]),
                "email": new_user["email"],
                "firstName": "Demo",
                "lastName": "User",
            },
            "token": access_token,
        },
    }


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Login and obtain a JWT token",
    responses={
        200: {"description": "Authentication successful — returns JWT in `data.token`"},
        401: {"description": "Invalid credentials"},
        422: {"description": "Validation error"},
    },
)
async def login(user: UserLogin, db=Depends(get_db)):
    """
    Authenticate with email + password and receive a JWT Bearer token.

    Use the returned `data.token` as `Authorization: Bearer <token>` on all
    protected endpoints.
    """
    logger.debug(f"Login attempt for email: {user.email}")

    # Find user by email
    db_user = await db.fetchrow(
        "SELECT id, username, email, password_hash, first_name, last_name FROM portfolio_service.users WHERE email = $1",
        user.email
    )

    if not db_user:
        logger.warning(f"Login failed: user not found for email {user.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )

    # Verify password
    if not verify_password(user.password, db_user["password_hash"]):
        logger.warning(f"Login failed: invalid password for email {user.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )

    # Generate JWT token
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.email}, expires_delta=access_token_expires
    )

    logger.info(f"User logged in successfully: {user.email}")

    return {
        "success": True,
        "data": {
            "user": {
                "id": str(db_user["id"]),
                "email": db_user["email"],
                "firstName": db_user["first_name"],
                "lastName": db_user["last_name"],
            },
            "token": access_token,
        },
    }


@router.get(
    "/validate",
    response_model=TokenValidation,
    summary="Validate a JWT token",
    responses={
        200: {"description": "Validation result — check the `valid` field"},
    },
)
async def validate_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """
    Validate a JWT Bearer token and return the associated user payload.

    Returns `{"valid": false}` (HTTP 200) for expired or malformed tokens
    instead of raising 401, so callers can handle it uniformly.
    """
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        email: str = payload.get("sub")
        if email is None:
            return {"valid": False}

        return {
            "valid": True,
            "user": {
                "id": "1",
                "email": email,
                "firstName": "Demo",
                "lastName": "User",
            },
        }
    except JWTError:
        return {"valid": False}


@router.get(
    "/test-db",
    summary="Test database connection",
    responses={
        200: {"description": "Database connection test"},
    },
)
async def test_db(conn=Depends(get_db)):
    """Test database connectivity"""
    try:
        result = await conn.fetchrow("SELECT COUNT(*) as count FROM portfolio_service.users")
        return {"status": "success", "user_count": result["count"]}
    except Exception as e:
        import logging
        logging.error(f"DB test error: {str(e)}")
        return {"status": "error", "message": str(e)}

@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get current user profile",
    responses={
        200: {"description": "Authenticated user profile"},
        401: {"description": "Missing or invalid token"},
    },
)
async def read_users_me():
    """
    Return the profile of the currently authenticated user.

    > **Note:** this endpoint is currently a demo stub — it always returns
    > the same mock user regardless of the token supplied.
    """
    return UserResponse(
        id=1,
        username="demo",
        email="demo@example.com",
        created_at=datetime.utcnow(),
    )
