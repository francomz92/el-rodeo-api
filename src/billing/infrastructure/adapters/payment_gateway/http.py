"""Ejecución de requests HTTP con lógica de reintentos para la API de MercadoPago.

Se extrajo de _client.py para reducir el tamaño del archivo. Provee la llamada
HTTP de bajo nivel con backoff exponencial, manejo de 4xx/5xx y reintento por
timeout.
"""

import asyncio
import uuid

import httpx

from src.billing.domain.exceptions import PaymentGatewayError


def _extract_mp_error(response: httpx.Response) -> str | None:
    """Extrae el mensaje de error de una response de error de MercadoPago."""
    try:
        data = response.json()
        return data.get("message") or data.get("error") or str(data)
    except Exception:
        return response.text[:500] if response.text else None


async def request(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    json_body: dict | None = None,
    idempotent: bool = False,
    max_retries: int = 3,
) -> dict:
    """Ejecuta un request HTTP con lógica de reintentos.

    Args:
        client: La instancia de httpx AsyncClient.
        method: Método HTTP.
        path: Ruta de la API (relativa a la URL base).
        json_body: Body JSON opcional.
        idempotent: Si se agrega el header x-idempotency-key.
        max_retries: Cantidad máxima de reintentos para errores 5xx.

    Returns:
        La response JSON parseada como dict.

    Raises:
        PaymentGatewayError: Ante un error de la API (4xx) o al agotar los reintentos.
    """
    headers: dict[str, str] = {}
    if idempotent:
        headers["x-idempotency-key"] = str(uuid.uuid4())

    last_error: Exception | None = None

    for attempt in range(max_retries):
        try:
            response = await client.request(
                method=method,
                url=path,
                headers=headers or None,
                json=json_body,
            )

            if response.is_success:
                return response.json()

            # 4xx — se mapea el error y se lanza de inmediato (sin reintento)
            if 400 <= response.status_code < 500:
                mp_error = _extract_mp_error(response)
                raise PaymentGatewayError(
                    message=mp_error or "Error de la API de MercadoPago",
                    # status_code refleja upstream_status: nuestra response repite
                    # el estado HTTP del gateway (contrato previo a F2-4, conservado).
                    status_code=response.status_code,
                    gateway_error=mp_error,
                    upstream_status=response.status_code,
                )

            # 5xx — se reintenta con backoff exponencial
            if response.status_code >= 500:
                last_error = PaymentGatewayError(
                    message=f"Error del servidor de MercadoPago (HTTP {response.status_code})",
                    status_code=response.status_code,
                    upstream_status=response.status_code,
                )
                if attempt < max_retries - 1:
                    wait = 2**attempt  # exponencial: 1s, 2s, 4s
                    await asyncio.sleep(wait)
                continue

        except httpx.TimeoutException as exc:
            if attempt == max_retries - 1:
                raise PaymentGatewayError(
                    message="Tiempo de espera agotado en la API de MercadoPago",
                    status_code=PaymentGatewayError.NO_RESPONSE_STATUS,
                    upstream_status=None,
                ) from exc
            await asyncio.sleep(2**attempt)
        except httpx.RequestError as exc:
            if attempt == max_retries - 1:
                raise PaymentGatewayError(
                    message=str(exc),
                    status_code=PaymentGatewayError.NO_RESPONSE_STATUS,
                    upstream_status=None,
                ) from exc
            await asyncio.sleep(2**attempt)

    # Si se agotaron los reintentos en 5xx
    if last_error:
        raise last_error

    return {}  # inalcanzable, satisface el tipo de retorno
