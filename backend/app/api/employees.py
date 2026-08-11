from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.employee import Employee
from app.schemas.employee import EmployeeDetailOut, EmployeeSummaryOut

router = APIRouter(prefix="/api/employees", tags=["employees"])


@router.get("", response_model=list[EmployeeSummaryOut])
def list_employees(
    department: str | None = None,
    role: str | None = None,
    employment_status: str | None = None,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    q = db.query(Employee).options(selectinload(Employee.skills))
    if department:
        q = q.filter(Employee.department == department)
    if role:
        q = q.filter(Employee.role == role)
    if employment_status:
        q = q.filter(Employee.employment_status == employment_status)
    employees = q.order_by(Employee.id).all()
    return [
        EmployeeSummaryOut(
            id=e.id, name=e.name, role=e.role, department=e.department,
            employment_status=e.employment_status, join_date=e.join_date,
            available_hours_per_week=e.available_hours_per_week, skill_count=len(e.skills),
        )
        for e in employees
    ]


@router.get("/{employee_id}", response_model=EmployeeDetailOut)
def get_employee(employee_id: str, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    emp = db.get(Employee, employee_id)
    if not emp:
        raise HTTPException(404, "Employee not found")
    return EmployeeDetailOut.model_validate(emp)
