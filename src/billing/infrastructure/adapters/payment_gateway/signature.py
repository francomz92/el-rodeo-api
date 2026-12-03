"""Validación de la firma de webhooks de MercadoPago.

Se extrajo de _client.py para reducir el tamaño del archivo. Función pura para la
verificación de la x-signature con HMAC-SHA256.
"""

import hashlib
import hmac
import re


def validate_signature(
    x_signature: str,
    x_request_id: str,
    data_id: str,
    secret: str,
) -> bool:
    """Valida la x-signature de un webhook IPN usando HMAC-SHA256.

    El formato del header x-signature de MP es: ts=<timestamp>|v1=<hmac_value>

    Los datos a firmar son:
        data_id + "\\n" + data_id + "|" + x_request_id + "\\n" + ts

    Args:
        x_signature: El valor del header x-signature (ts=...|v1=...).
        x_request_id: El valor del header x-request-id.
        data_id: El valor del query parameter data.id.
        secret: La clave secreta del webhook.

    Returns:
        True si la firma es válida.
    """
    if not x_signature or not secret:
        return False

    # Parsea ts y v1 del header x-signature
    ts_match = re.search(r"ts=(\d+)", x_signature)
    v1_match = re.search(r"v1=([A-Fa-f0-9]+)", x_signature)

    if not ts_match or not v1_match:
        return False

    ts = ts_match.group(1)
    expected_hmac = v1_match.group(1)

    # Construye la cadena de datos a firmar
    data_to_sign = f"{data_id}\n{data_id}|{x_request_id}\n{ts}"

    # Calcula el HMAC-SHA256
    computed = hmac.new(
        key=secret.encode("utf-8"),
        msg=data_to_sign.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).hexdigest()

    # Comparación en tiempo constante para prevenir ataques de temporización
    return hmac.compare_digest(computed, expected_hmac)
