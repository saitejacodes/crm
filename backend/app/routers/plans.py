from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user, require
from ..db import get_db
from ..models import Plan, User
from ..schemas import PlanIn, PlanOut
from ..services import audit, require_found

router = APIRouter(prefix="/api/plans", tags=["plans"])


@router.get("", response_model=list[PlanOut])
def list_plans(include_inactive: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Plan).order_by(Plan.duration_days, Plan.price)
    if not include_inactive or user.role == "member":
        q = q.where(Plan.is_active.is_(True))
    return db.scalars(q).all()


@router.post("", response_model=PlanOut, status_code=201)
def create_plan(body: PlanIn, user: User = Depends(require("owner")), db: Session = Depends(get_db)):
    p = Plan(**body.model_dump())
    db.add(p)
    db.flush()
    audit(db, user, "plan_create", "plan", p.id, None, body.model_dump())
    db.commit()
    return p


@router.put("/{plan_id}", response_model=PlanOut)
def update_plan(plan_id: int, body: PlanIn, user: User = Depends(require("owner")), db: Session = Depends(get_db)):
    p = require_found(db.get(Plan, plan_id), "Plan")
    new = body.model_dump()
    before = {k: getattr(p, k) for k in new}
    for k, v in new.items():
        setattr(p, k, v)
    audit(db, user, "plan_update", "plan", p.id, before, new)
    db.commit()
    return p
