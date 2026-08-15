import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.employee import Employee
from app.models.execution import ProjectTask, ResourceCalendar
from app.models.user import User
from app.schemas.resource_calendar import ResourceCalendarOut
from app.services.resource_calendar import check_employee_availability_for_task, rebuild_resource_calendar

router = APIRouter(prefix="/api", tags=["resource-calendar"])
settings = get_settings()


def _resolve_range(date_from: dt.date | None, date_to: dt.date | None) -> tuple[dt.date, dt.date]:
    resolved_from = date_from or dt.date.today()
    resolved_to = date_to or (resolved_from + dt.timedelta(days=settings.RESOURCE_CALENDAR_DEFAULT_HORIZON_DAYS))
    if resolved_to < resolved_from:
        raise HTTPException(400, "date_to must not be before date_from")
    if (resolved_to - resolved_from).days > settings.RESOURCE_CALENDAR_MAX_RANGE_DAYS:
        raise HTTPException(400, f"Range cannot exceed {settings.RESOURCE_CALENDAR_MAX_RANGE_DAYS} days")
    return resolved_from, resolved_to


@router.post("/employees/{employee_id}/resource-calendar/rebuild")
def rebuild_employee_resource_calendar(
    employee_id: str,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    if not db.get(Employee, employee_id):
        raise HTTPException(404, "Employee not found")
    resolved_from, resolved_to = _resolve_range(date_from, date_to)

    days_computed = rebuild_resource_calendar(db, employee_id, resolved_from, resolved_to)
    return {
        "employee_id": employee_id,
        "date_from": resolved_from.isoformat(),
        "date_to": resolved_to.isoformat(),
        "days_computed": days_computed,
    }


@router.get("/employees/{employee_id}/resource-calendar", response_model=list[ResourceCalendarOut])
def get_employee_resource_calendar(
    employee_id: str,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    if not db.get(Employee, employee_id):
        raise HTTPException(404, "Employee not found")
    resolved_from, resolved_to = _resolve_range(date_from, date_to)

    rows = (
        db.query(ResourceCalendar)
        .filter(
            ResourceCalendar.employee_id == employee_id,
            ResourceCalendar.date >= resolved_from,
            ResourceCalendar.date <= resolved_to,
        )
        .order_by(ResourceCalendar.date.asc())
        .all()
    )
    return [ResourceCalendarOut.model_validate(r) for r in rows]


@router.get("/tasks/{task_id}/availability/{employee_id}")
def get_task_availability_for_employee(
    task_id: int,
    employee_id: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    if not db.get(ProjectTask, task_id):
        raise HTTPException(404, "Task not found")
    if not db.get(Employee, employee_id):
        raise HTTPException(404, "Employee not found")
    try:
        return check_employee_availability_for_task(db, employee_id, task_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
