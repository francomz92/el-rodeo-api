from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from src.auth.domain.entities._user_role import UserRole
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    GetCurrentUser,
    require_role,
)
from src.billing.infrastructure.presentation.dependencies.entitlement_dependencies import (
    require_feature,
)
from src.calendar.domain.value_objects.calendar_event_value_object import (
    CalendarEventCreationValueObject,
    CalendarEventsListQueryParamsValueObject,
    CalendarEventUpdateValueObject,
)
from src.calendar.infrastructure.adapters.http.input.calendar_event_schemas import (
    CalendarEventCreationSchema,
    CalendarEventsQueryParams,
    CalendarEventUpdateSchema,
)
from src.calendar.infrastructure.adapters.http.output.calendar_events_schemas import CalendarEventSchema
from src.calendar.infrastructure.presentation.dependencies.calendar_events import (
    GetDeleteCalendarEventCase,
    GetListCalendarEventsCase,
    GetRegisterCalendarEventCase,
    GetUpdateCalendarEventCase,
)
from src.common.domain.exceptions import NotPermissionError


def _get_calendar_tenant_id(current_user: GetCurrentUser) -> UUID:
    """Exige un tenant para las operaciones de calendario y devuelve su identificador."""
    if current_user.tenant_id is None:
        raise NotPermissionError("Se requiere un tenant para acceder a los eventos del calendario.")
    return current_user.tenant_id


GetCalendarTenantId = Annotated[UUID, Depends(_get_calendar_tenant_id)]

events_router = APIRouter(
    prefix="/events",
    responses={401: {}, 403: {}},
    dependencies=[require_role(UserRole.VIEWER), require_feature("calendar.read")],
)


@events_router.post(
    path="",
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un nuevo evento de calendario del usuario en la base de datos.",
    response_model=CalendarEventSchema,
    dependencies=[require_role(UserRole.EDITOR), require_feature("calendar.write")],
)
async def create_calendar_event(
    current_user: GetCurrentUser,
    calendar_event_case: GetRegisterCalendarEventCase,
    data: CalendarEventCreationSchema,
    tenant_id: GetCalendarTenantId,
):
    event_data = CalendarEventCreationValueObject(
        **data.model_dump(exclude_unset=True),
        user_id=current_user.id,
    )
    return await calendar_event_case.execute(data=event_data, tenant_id=tenant_id)


@events_router.put(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    summary="Actualizar los datos de un evento en la base de datos.",
    response_model=CalendarEventSchema,
    dependencies=[require_role(UserRole.EDITOR), require_feature("calendar.write")],
)
async def update_event(
    id: UUID,
    current_user: GetCurrentUser,
    calendar_event_case: GetUpdateCalendarEventCase,
    data: CalendarEventUpdateSchema,
    tenant_id: GetCalendarTenantId,
):
    payload = CalendarEventUpdateValueObject(
        **data.model_dump(exclude_unset=True),
        user_id=current_user.id,
    )
    return await calendar_event_case.execute(
        id=id,
        data=payload,
        tenant_id=tenant_id,
    )


@events_router.delete(
    path="/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar un evento de calendario de la base de datos.",
    dependencies=[require_role(UserRole.ADMIN), require_feature("calendar.write")],
)
async def delete_event(
    id: UUID,
    current_user: GetCurrentUser,
    calendar_event_case: GetDeleteCalendarEventCase,
    _tenant_id: GetCalendarTenantId,
):
    return await calendar_event_case.execute(
        id=id,
    )


@events_router.get(
    path="",
    status_code=status.HTTP_200_OK,
    summary="Listar todos los eventos de calendario de un usuario.",
    response_model=list[CalendarEventSchema],
)
async def list_calendar_events(
    current_user: GetCurrentUser,
    calendar_event_case: GetListCalendarEventsCase,
    query_params: Annotated[CalendarEventsQueryParams, Query()],
    _tenant_id: GetCalendarTenantId,
):
    filters = CalendarEventsListQueryParamsValueObject(
        **query_params.model_dump(
            exclude_unset=True,
            exclude={"limit", "offset", "order_by"},
        ),
    )
    return await calendar_event_case.execute(filters=filters, order_by=query_params.order_by)
