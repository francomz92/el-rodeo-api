from pydantic import BaseModel


class LoginResponseSchema(BaseModel):
    access_token: str
    refresh_token: str


class WsTokenResponse(BaseModel):
    """Esquema de response para el endpoint del token WS."""

    ws_token: str


class RefreshResponseSchema(BaseModel):
    access_token: str
    refresh_token: str
