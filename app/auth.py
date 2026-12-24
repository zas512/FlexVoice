from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from pydantic import BaseModel

from app.config import config
from app.db.database import AsyncSessionLocal, ensure_db_connected

# Security configuration
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 8

# OAuth2 scheme for the admin API
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/admin/login")


class Token(BaseModel):
    access_token: str
    token_type: str


class TokenData(BaseModel):
    username: Optional[str] = None


class User(BaseModel):
    username: str
    full_name: Optional[str] = None
    disabled: Optional[bool] = None


def get_password_hash(password: str) -> str:
    """Hash a password (bcrypt, 72-byte truncation handled by the library)."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except ValueError:
        return False


async def get_user(username: str) -> Optional[dict]:
    """Look up a user from the database."""
    async with AsyncSessionLocal() as db:
        row = await db.user.find_unique(where={"username": username})
        if not row:
            return None
        return {
            "username": row.username,
            "hashed_password": row.hashed_password,
            "full_name": row.full_name,
            "disabled": not row.is_active,
        }


async def authenticate_user(username: str, password: str) -> Optional[dict]:
    """Authenticate user credentials."""
    user = await get_user(username)
    if not user:
        return None
    if not verify_password(password, user["hashed_password"]):
        return None
    return user


async def ensure_admin_user() -> None:
    """Idempotently create the admin user from env vars (used at startup + seed)."""
    if not config.ADMIN_PASSWORD:
        return
    async with AsyncSessionLocal() as db:
        existing = await db.user.find_unique(where={"username": config.ADMIN_USERNAME})
        if existing:
            return
        await db.user.create(
            data={
                "username": config.ADMIN_USERNAME,
                "hashed_password": get_password_hash(config.ADMIN_PASSWORD),
                "full_name": "FlexVoice Admin",
                "is_active": True,
            }
        )


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a JWT access token."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, config.JWT_SECRET, algorithm=ALGORITHM)


async def get_current_user(token: str = Depends(oauth2_scheme)) -> User:
    """Get the current authenticated user from a JWT token."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, config.JWT_SECRET, algorithms=[ALGORITHM])
        username: Optional[str] = payload.get("sub")
        if username is None:
            raise credentials_exception
        token_data = TokenData(username=username)
    except JWTError:
        raise credentials_exception

    user = await get_user(username=token_data.username)
    if user is None:
        raise credentials_exception

    return User(username=user["username"], full_name=user["full_name"], disabled=user["disabled"])


async def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    """Check that the current user is active."""
    if current_user.disabled:
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user


def _canonical_uri(request: Request) -> str:
    """Build the request URI the way Twilio sees it, honoring reverse-proxy headers."""
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.url.netloc
    uri = f"{proto}://{host}{request.url.path}"
    if request.url.query:
        uri += f"?{request.url.query}"
    return uri


async def verify_twilio_request(request: Request) -> None:
    """Reject webhook requests that are not signed by Twilio.

    Signature validation is only enforced when TWILIO_AUTH_TOKEN is set (i.e. in any
    real deployment). Without a configured auth token the endpoint refuses to pass
    silently instead: it logs a warning and allows the request so local development
    stays possible before Twilio credentials are wired up.
    """
    from twilio.request_validator import RequestValidator

    auth_token = config.TWILIO_AUTH_TOKEN
    if not auth_token:
        if not config.unsigned_local_calls():
            raise HTTPException(status_code=503, detail="Twilio verification is unavailable")
        return

    signature = request.headers.get("X-Twilio-Signature", "")
    # Pass the parsed FormData straight to the validator — it supports .getlist()
    # (which FormData provides), so rebuilding a plain dict here would break it.
    form = await request.form()

    validator = RequestValidator(auth_token)
    if not validator.validate(_canonical_uri(request), form, signature):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Twilio signature",
        )
