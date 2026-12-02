from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import reference_batches, reference_validation_repo as repo
from domain.schemas import ReferenceBatchInput

router = APIRouter(tags=["参考谱批次验谱"])


@router.post("/reference-batches", status_code=202)
def submit_batch(body: ReferenceBatchInput, actor=Depends(allow("admin"))):
    """登记一批新收参考谱并安排验谱；启用前不进入现用谱、不参与任何拟合。"""
    with transaction() as conn:
        return reference_batches.register_batch(conn, body, actor)


@router.get("/reference-batches")
def list_batches(construction: str | None = None, _=Depends(allow())):
    with transaction() as conn:
        return {"batches": repo.list_batches(conn, construction)}


@router.get("/reference-batches/{batch_id}")
def batch_detail(batch_id: int, _=Depends(allow())):
    """查本批是否启用，以及最新一轮每条留样的新旧重建误差；fresh 表示结果相对当前现用谱是否仍有效。"""
    with transaction() as conn:
        return repo.describe_batch(conn, batch_id)


@router.post("/reference-batches/{batch_id}/revalidate", status_code=202)
def revalidate(batch_id: int, _=Depends(allow("admin"))):
    """同纸族另一批先启用后，把本批并入新版现用谱重新验谱。"""
    with transaction() as conn:
        return reference_batches.revalidate(conn, batch_id)


@router.post("/reference-batches/{batch_id}/enable", status_code=200)
def enable(batch_id: int, _=Depends(allow("admin"))):
    """一次性切换现用谱：全部留样误差都没变大且结果未过期才允许。"""
    with transaction() as conn:
        return reference_batches.enable(conn, batch_id)
