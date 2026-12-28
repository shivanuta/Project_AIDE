
import os

from fastapi import Depends, HTTPException, Request, status

from app.auth.service import get_session, verify_csrf_token
from app.auth.security import ROLE_PERMISSIONS


SESSION_COOKIE_NAME = "aide_session"


def get_current_user(request: Request):
    session_token = request.cookies.get(SESSION_COOKIE_NAME)

    if not session_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    session = get_session(session_token)

    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid.",
        )

    request.state.auth_session = session

    return {
        "id": session["user_id"],
        "username": session["username"],
        "display_name": session["display_name"],
        "role": session["role"],
    }


def require_permission(permission: str):
    def dependency(
        request: Request,
        current_user=Depends(get_current_user),
    ):
        role = current_user["role"]
        permissions = ROLE_PERMISSIONS.get(role, set())

        if "*" not in permissions and permission not in permissions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )

        if request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
            csrf_token = request.headers.get("X-CSRF-Token")
            session = request.state.auth_session

            if not verify_csrf_token(session, csrf_token):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Invalid or missing CSRF token.",
                )

        return current_user

    return dependency


def cookie_secure_enabled():
    return os.getenv("AIDE_COOKIE_SECURE", "false").lower() in {
        "1", "true", "yes"
    }

def require_csrf(
    request: Request,
    current_user=Depends(get_current_user),
):
    session = request.state.auth_session
    csrf_token = request.headers.get("X-CSRF-Token")

    if not verify_csrf_token(session, csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )

    return current_user
