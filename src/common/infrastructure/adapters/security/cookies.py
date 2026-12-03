"""Utilidades de cookies de autenticación para establecer y limpiar cookies HttpOnly Secure SameSite.

Proporciona funciones para gestionar las cookies de access y refresh token de los clientes web.
"""

from typing import Any

from fastapi import Response


def set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    settings: Any,  # Objeto de configuración — evita imports circulares
) -> None:
    """Establece las cookies HttpOnly Secure SameSite de access y refresh token.

    Args:
        response: Response de FastAPI sobre el que adjuntar las cookies.
        access_token: Cadena del token de acceso JWT.
        refresh_token: Cadena del token de refresco JWT.
        settings: Configuración de la aplicación (debe tener COOKIE_DOMAIN, COOKIE_SECURE).
    """
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",  # strict o lax según las necesidades
        path="/",
        max_age=900,  # 15 minutos en segundos
        domain=settings.COOKIE_DOMAIN,
    )
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",  # strict o lax según las necesidades
        path="/",
        max_age=604800,  # 7 días en segundos
        domain=settings.COOKIE_DOMAIN,
    )


def clear_auth_cookies(response: Response, settings: Any) -> None:
    """Limpia ambas cookies de autenticación estableciendo valores vacíos con max_age=0.

    Args:
        response: Response de FastAPI sobre el que limpiar las cookies.
        settings: Configuración de la aplicación (debe tener COOKIE_DOMAIN, COOKIE_SECURE).
    """
    response.set_cookie(
        key="access_token",
        value="",
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        path="/",
        max_age=0,
        domain=settings.COOKIE_DOMAIN,
    )
    response.set_cookie(
        key="refresh_token",
        value="",
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        path="/",
        max_age=0,
        domain=settings.COOKIE_DOMAIN,
    )
