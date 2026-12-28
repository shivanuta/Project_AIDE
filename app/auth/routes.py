
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth.dependencies import (
    SESSION_COOKIE_NAME,
    cookie_secure_enabled,
    get_current_user,
    require_csrf,
)
from app.auth.security import generate_csrf_token, hash_token
from app.auth.service import (
    authenticate_user,
    change_password,
    create_session,
    revoke_session,
)
from app.database import get_connection


router = APIRouter(prefix="/auth", tags=["Authentication"])

SESSION_MAX_AGE = 12 * 60 * 60


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=1024)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=14, max_length=1024)


def request_metadata(request: Request):
    ip_address = (
        request.client.host
        if request.client
        else "unknown"
    )
    user_agent = request.headers.get("user-agent", "")[:500]
    return ip_address, user_agent


def set_session_cookie(response: Response, token: str):
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        secure=cookie_secure_enabled(),
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response):
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=cookie_secure_enabled(),
        httponly=True,
        samesite="lax",
    )


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
):
    ip_address, user_agent = request_metadata(request)

    user = authenticate_user(
        payload.username,
        payload.password,
        ip_address,
        user_agent,
    )

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password.",
        )

    session = create_session(
        user["id"],
        ip_address,
        user_agent,
    )

    set_session_cookie(response, session["session_token"])

    return {
        "message": "Login successful.",
        "user": user,
        "csrf_token": session["csrf_token"],
    }


@router.post(
    "/logout",
    dependencies=[Depends(require_csrf)],
)
def logout(
    request: Request,
    response: Response,
    current_user=Depends(get_current_user),
):
    session_token = request.cookies.get(SESSION_COOKIE_NAME)

    revoke_session(session_token)
    clear_session_cookie(response)

    return {"message": "Logged out successfully."}


@router.get("/me")
def current_user_profile(
    current_user=Depends(get_current_user),
):
    return {"user": current_user}


@router.get("/csrf")
def refresh_csrf_token(
    request: Request,
    current_user=Depends(get_current_user),
):
    session_token = request.cookies.get(SESSION_COOKIE_NAME)
    new_token = generate_csrf_token()

    connection = get_connection()

    try:
        cursor = connection.execute(
            """
            UPDATE auth_sessions
            SET csrf_token_hash = ?
            WHERE token_hash = ?
              AND revoked_at IS NULL
            """,
            (
                hash_token(new_token),
                hash_token(session_token),
            ),
        )

        connection.commit()

        if cursor.rowcount != 1:
            raise HTTPException(
                status_code=401,
                detail="Session is no longer valid.",
            )

    finally:
        connection.close()

    return {"csrf_token": new_token}


@router.post(
    "/change-password",
    dependencies=[Depends(require_csrf)],
)
def update_password(
    payload: PasswordChangeRequest,
    request: Request,
    response: Response,
    current_user=Depends(get_current_user),
):
    try:
        change_password(
            current_user["id"],
            payload.current_password,
            payload.new_password,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    clear_session_cookie(response)

    return {
        "message": "Password changed. Please log in again."
    }