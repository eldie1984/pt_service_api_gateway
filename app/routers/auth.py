import hashlib
import logging
from datetime import datetime, timedelta
from typing import Optional

import bcrypt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from joserfc import jwt
from joserfc.errors import JoseError  # Replaces JWTError
from joserfc.jwk import OctKey
from passlib.context import CryptContext
from pydantic import BaseModel, Field

from app.config import settings
from app.database.connection import get_db

router = APIRouter()
security = HTTPBearer()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
logger = logging.getLogger(__name__)

# --- ADD THIS: Initialize the Symmetric/Octet Key for joserfc ---
# We use OctKey.import_key to safely parse your config secret
jwt_key = OctKey.import_key(settings.SECRET_KEY)


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, examples=["johndoe"])
    email: str = Field(..., examples=["john@example.com"])
    password: str = Field(..., min_length=8, examples=["s3cr3tP@ss"])

    model_config = {
        "json_schema_extra": {
            "example": {
                "username": "johndoe",
                "email": "john@example.com",
                "password": "s3cr3tP@ss",
            }
        }
    }


class UserLogin(BaseModel):
    email: str = Field(..., examples=["john@example.com"])
    password: str = Field(..., examples=["s3cr3tP@ss"])

    model_config = {
        "json_schema_extra": {
            "example": {"email": "john@example.com", "password": "s3cr3tP@ss"}
        }
    }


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
        examples=[
            {
                "user": {
                    "id": "1",
                    "email": "john@example.com",
                    "firstName": "John",
                    "lastName": "Doe",
                },
                "token": "<jwt>",
            }
        ],
    )


class TokenValidation(BaseModel):
    valid: bool
    user: UserData | None = None


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    created_at: datetime


class PreferecesUpdate(BaseModel):
    display_name: Optional[str] = Field(None, examples=["Renamed Bot"])
    base_currency: Optional[str] = Field(None, examples=["USD"])
    theme: Optional[str] = Field(None, examples=["dark"])
    risk_tolerance: Optional[str] = Field(None, examples=["MODERATE"])
    default_order_type: Optional[str] = Field(None, examples=["MARKET"])
    default_quantity: Optional[float] = Field(None, examples=[10.0])
    confirm_before_submit: Optional[bool] = Field(None, examples=[True])
    auto_analyze_on_select: Optional[bool] = Field(None, examples=[False])
    notify_agent_signals: Optional[bool] = Field(None, examples=[True])
    notify_order_fills: Optional[bool] = Field(None, examples=[True])
    session_timeout: Optional[str] = Field(None, examples=["1 hour"])


def hash_password(password: str):
    try:
        # 1. Create a SHA-256 hash of password
        # This turns any length password into a 32-byte hash
        password_hash = hashlib.sha256(password.encode()).digest()

        # 2. Bcrypt the SHA-256 hash
        salt = bcrypt.gensalt()
        return bcrypt.hashpw(password_hash, salt).decode("utf-8")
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
    return check_password(plain_password, hashed_password.encode("utf-8"))


def get_password_hash(password: str) -> str:
    # bcrypt has a 72-byte limit, truncate if necessary
    return hash_password(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})

    # UPDATED: Pass the jwt_key object and algorithms as a list for joserfc
    encoded_jwt = jwt.encode(to_encode, jwt_key, algorithms=[settings.ALGORITHM])
    return encoded_jwt


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db=Depends(get_db),
):
    logger.debug("Validating JWT token")
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        # UPDATED: Use jwt_key object and specify algorithms
        payload = jwt.decode(
            credentials.credentials,
            jwt_key,
            algorithms=[settings.ALGORITHM],
        )
        email: str = payload.get("sub")
        if email is None:
            logger.warning("Token validation failed: no email in payload")
            raise credentials_exception
        logger.debug(f"Token validated for user: {email}")
    except JoseError as e:  # UPDATED: Catch JoseError
        logger.warning(f"JWT validation failed: {e}")
        raise credentials_exception

    # Fetch user from database...
    user = await db.fetchrow(
        "SELECT id, username, email FROM portfolio_service.users WHERE email = $1",
        email,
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
        user.email,
        user.username,
    )

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or username already registered",
        )

    # Hash password and create user
    hashed_password = get_password_hash(user.password)
    max_retries = 3
    for attempt in range(max_retries):
        try:
            async with db.acquire() as connection:
                new_user = await connection.fetchrow(
                    """
                INSERT INTO portfolio_service.users
                (username, email, password_hash, created_at)
                VALUES ($1, $2, $3, $4)
                RETURNING id, username, email, created_at
                """,
                    user.username,
                    user.email,
                    hashed_password,
                    datetime.utcnow(),
                )
                break
        except Exception as e:
            import logging

            logging.error(f"Database error in register: {str(e)}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to create user: {str(e)}",
            )
    # todo: fix timedelta to be getted from preferences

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
    user_rec = await db.fetchrow(
        "SELECT id, username, email, password_hash, "
        "first_name, last_name FROM portfolio_service.users "
        "WHERE email = $1",
        user.email,
    )

    if not user_rec:
        logger.warning(f"Login failed: user not found for email {user.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )

    # Verify password
    if not verify_password(user.password, user_rec["password_hash"]):
        logger.warning(f"Login failed: invalid password for email {user.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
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
                "id": str(user_rec["id"]),
                "email": user_rec["email"],
                "firstName": user_rec["first_name"],
                "lastName": user_rec["last_name"],
            },
            "token": access_token,
        },
    }


@router.get(
    "/validate",
    response_model=TokenValidation,
    summary="Validate a JWT token",
)
async def validate_token(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    try:
        # UPDATED: Use jwt_key object
        payload = jwt.decode(
            credentials.credentials,
            jwt_key,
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
    except JoseError:  # UPDATED: Catch JoseError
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
        result = await conn.fetchrow(
            "SELECT COUNT(*) as count FROM portfolio_service.users"
        )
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


@router.get(
    "/preferences",
    summary="Get current user profile",
    responses={
        200: {"description": "Authenticated user profile"},
        401: {"description": "Missing or invalid token"},
    },
)
async def user_preferences(
    current_user: dict = Depends(get_current_user), db=Depends(get_db)
):
    """
    Return the profile of the currently authenticated user.

    > **Note:** this endpoint is currently a demo stub — it always returns
    > the same mock user regardless of the token supplied.
    """
    try:
        user_id = current_user["id"]

        # FIXED: Added theme param, re-indexed $1-$12
        result = await db.fetchrow(
            "select * from portfolio_service.users where id = $1", user_id
        )
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting portfolios: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve portfolios")


@router.put(
    "/preferences",
    summary="Update user preferences",
    responses={
        200: {"description": "User preferences updated"},
        401: {"description": "Missing or invalid token"},
    },
)
async def update_user_preferences(
    update_data: PreferecesUpdate,
    current_user: dict = Depends(get_current_user),
    request: Request = None,
    db=Depends(get_db),
):
    """
    Update the preferences of the currently authenticated user.
    """
    try:
        user_id = current_user["id"]

        # FIXED: Added theme param, re-indexed $1-$12
        result = await db.fetchrow(
            """UPDATE portfolio_service.users
               SET
                    display_name = $1, 
                    base_currency = $2, 
                    theme = $3, 
                    risk_tolerance = $4, 
                    default_order_type = $5, 
                    default_quantity = $6,
                    confirm_before_submit = $7, 
                    auto_analyze_on_select = $8, 
                    notify_agent_signals = $9, 
                    notify_order_fills = $10, 
                    session_timeout =  $11
               WHERE id = $12
               RETURNING *;""",
            update_data.display_name,  # $1
            update_data.base_currency,  # $2
            update_data.theme,  # $3
            update_data.risk_tolerance,  # $4
            update_data.default_order_type,  # $5
            update_data.default_quantity,  # $6
            update_data.confirm_before_submit,  # $7
            update_data.auto_analyze_on_select,  # $8
            update_data.notify_agent_signals,  # $9
            update_data.notify_order_fills,  # $10
            update_data.session_timeout,  # $11
            user_id,  # $12
        )

        if not result:
            raise HTTPException(status_code=404, detail="User not found")

        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating user preferences: {e}")
        raise HTTPException(status_code=500, detail="Failed to update user preferences")
