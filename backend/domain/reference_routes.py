from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import reference_validation_repo as repo
from domain.schemas import HoldoutInput

router = APIRouter(tags=["弯曲设备参考谱与留样"])


@router.post("/reference-holdouts", status_code=201)
def register_holdout(body: HoldoutInput, actor=Depends(allow("admin"))):
    """登记验谱留样：单独保存，任何拟合都不会读取它。"""
    with transaction() as conn:
        return repo.register_holdout(conn, body, actor["id"])


@router.get("/reference-holdouts")
def holdouts(construction: str | None = None, _=Depends(allow())):
    with transaction() as conn:
        return {"holdouts": repo.list_holdouts(conn, construction)}


@router.get("/reference-bend-profiles")
def summary(_=Depends(allow())):
    with transaction() as conn:
        rows = conn.execute(
            """SELECT p.construction,
                      count(*) FILTER (WHERE p.batch_id IS NULL OR b.status='enabled') AS active_profiles,
                      count(*) FILTER (WHERE b.status IN ('validating','passed','rejected')) AS pending_profiles,
                      count(*) AS total_profiles
               FROM reference_bend_profiles p
               LEFT JOIN reference_batches b ON b.id=p.batch_id
               GROUP BY p.construction ORDER BY p.construction"""
        ).fetchall()
        holdout_rows = conn.execute(
            "SELECT construction, count(*) AS holdouts FROM reference_holdouts GROUP BY construction ORDER BY construction"
        ).fetchall()
    return {"reference_cohorts": rows, "holdout_cohorts": holdout_rows}
