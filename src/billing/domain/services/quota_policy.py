"""Política de quota — la regla pura de aplicación de quotas.

Decide si una escritura solicitada todavía entra en la quota del plan del
tenant. Es libre de I/O a propósito (odd/tasks/pro-feature-gate.md S7): el
llamador resuelve la quota correspondiente desde el plan y el uso actual desde
la tabla dueña del recurso (S5), y luego delega la decisión aquí.

Dos reglas dan forma a la decisión:

* la regla de crecimiento (S7 de ``pro-feature-gate.md``) — ``current_usage + delta``
  no debe superar el límite;
* la regla de solo lectura (S2/S9 de ``odd/tasks/quota-enforcement.md``) — por
  encima del límite solo pasan las escrituras que reducen el uso. Una escritura
  ``NEUTRAL`` (una edición que no cambia ninguna fila contada) se bloquea
  exactamente cuando el uso ya está por encima del límite, y una escritura
  ``SHRINK`` siempre se permite: sin esa excepción, un tenant por encima del
  límite no podría regularizarse, porque vender y desactivar también son
  escrituras.

Se mantiene fuera de ``CheckQuotaCase`` para que la aritmética de quotas se
pueda reutilizar y probar sin una unidad de trabajo, y para que un llamador que
ya posee la UoW compartida con alcance de request nunca vuelva a entrar en ella.
"""

from enum import StrEnum

from src.billing.domain.entities.plans import QuotaEntity
from src.billing.domain.exceptions import QuotaExceededException


class QuotaOperation(StrEnum):
    """Qué le hace una escritura al uso contado de un recurso (S9).

    El eje es el que fija ``odd/tasks/quota-enforcement.md`` S9: una escritura o
    suma uso (``GROW``), o lo deja igual (``NEUTRAL``) o lo reduce (``SHRINK``).
    Por encima del límite solo sobrevive ``SHRINK`` (S2), porque de lo contrario
    un tenant por encima del límite no podría regularizarse.
    """

    GROW = "grow"
    NEUTRAL = "neutral"
    SHRINK = "shrink"


def enforce_quota(
    *,
    quota: QuotaEntity | None,
    current_usage: int,
    delta: int = 1,
    resource_name: str,
    operation: QuotaOperation = QuotaOperation.GROW,
) -> None:
    """Aplica una regla de quota contra valores ya resueltos.

    Args:
        quota: La quota del plan que corresponde al recurso, o ``None`` cuando el
            plan no limita ese recurso (permitido).
        current_usage: Uso contado en la tabla dueña del recurso.
        delta: La cantidad de recurso que solicita un ``GROW``. Se ignora en las
            demás operaciones, que por definición no suman uso.
        resource_name: Recurso que se está verificando (por ejemplo, ``"animals"``);
            solo se usa para armar el payload de la excepción.
        operation: Qué le hace la escritura al uso contado (S9). Por defecto
            ``GROW``, la regla preexistente.

    Raises:
        QuotaExceededException: Si un ``GROW`` llevaría el uso por encima de
            ``quota.limit``, o si se intenta una escritura ``NEUTRAL`` cuando el
            uso ya está por encima de ese límite (S2: modo de solo lectura).

    Returns:
        None cuando el request entra en la quota, es ilimitado o reduce el uso.
    """
    if quota is None:
        # No hay quota definida para este recurso — se permite.
        return

    if quota.limit == -1:
        # Una quota ilimitada nunca bloquea.
        return

    if operation is QuotaOperation.SHRINK:
        # S2: una operación que reduce el uso siempre se permite; de lo
        # contrario, un tenant por encima del límite nunca podría volver a
        # quedar por debajo de él.
        return

    requested = delta if operation is QuotaOperation.GROW else 0
    if current_usage + requested > quota.limit:
        raise QuotaExceededException(
            resource_name=resource_name,
            limit=quota.limit,
            current_usage=current_usage,
        )
