import hashlib
import json

from core.errors import DomainError


# ---- 留样 ----------------------------------------------------------------

def register_holdout(conn, body, actor):
    if max(body.resistance) - min(body.resistance) < 0.05:
        raise DomainError(409, "A flat holdout is not a bend measurement")
    return conn.execute(
        """INSERT INTO reference_holdouts(code,construction,resistance,registered_by)
           VALUES (%s,%s,%s,%s) RETURNING *""",
        (body.code, body.construction, body.resistance, actor),
    ).fetchone()


def list_holdouts(conn, construction=None):
    if construction is None:
        return conn.execute(
            "SELECT code,construction,resistance,registered_at FROM reference_holdouts "
            "ORDER BY construction,code"
        ).fetchall()
    return conn.execute(
        "SELECT code,construction,resistance,registered_at FROM reference_holdouts "
        "WHERE construction=%s ORDER BY code",
        (construction,),
    ).fetchall()


# ---- 现用谱（active cohort）-------------------------------------------------

def active_cohort(conn, construction):
    """接单重建使用的现用谱：种子谱（batch_id 为空）与已启用批次的谱。"""
    return conn.execute(
        """SELECT p.code,p.resistance FROM reference_bend_profiles p
           LEFT JOIN reference_batches b ON b.id=p.batch_id
           WHERE p.construction=%s
             AND (p.batch_id IS NULL OR b.status='enabled')
           ORDER BY p.code""",
        (construction,),
    ).fetchall()


def active_cohort_values(conn, construction):
    return [row["resistance"] for row in active_cohort(conn, construction)]


def holdout_values(conn, construction):
    return [row["resistance"] for row in conn.execute(
        "SELECT resistance FROM reference_holdouts WHERE construction=%s ORDER BY code",
        (construction,),
    ).fetchall()]


def cohort_sha256(rows):
    payload = [[row["code"], row["resistance"]] for row in rows]
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def holdout_sha256(rows):
    payload = [[row["code"], row["resistance"]] for row in rows]
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


# ---- 批次 ----------------------------------------------------------------

def get_batch(conn, batch_id, lock=False):
    sql = "SELECT * FROM reference_batches WHERE id=%s"
    if lock:
        sql += " FOR UPDATE"
    row = conn.execute(sql, (batch_id,)).fetchone()
    if row is None:
        raise DomainError(404, "Reference batch not found")
    return row


def list_batches(conn, construction=None):
    if construction is None:
        return conn.execute(
            "SELECT * FROM reference_batches ORDER BY construction,id"
        ).fetchall()
    return conn.execute(
        "SELECT * FROM reference_batches WHERE construction=%s ORDER BY id",
        (construction,),
    ).fetchall()


def batch_profile_count(conn, batch_id):
    return conn.execute(
        "SELECT count(*) AS n FROM reference_bend_profiles WHERE batch_id=%s",
        (batch_id,),
    ).fetchone()["n"]


def running_round_exists(conn, batch_id):
    return conn.execute(
        "SELECT 1 FROM batch_validation_rounds WHERE batch_id=%s AND status='running' LIMIT 1",
        (batch_id,),
    ).fetchone() is not None


def latest_round(conn, batch_id):
    return conn.execute(
        "SELECT * FROM batch_validation_rounds WHERE batch_id=%s ORDER BY round_no DESC LIMIT 1",
        (batch_id,),
    ).fetchone()


def round_errors(conn, round_id):
    return conn.execute(
        "SELECT * FROM batch_holdout_errors WHERE round_id=%s ORDER BY holdout_code",
        (round_id,),
    ).fetchall()


def describe_batch(conn, batch_id):
    """接口视图：批次状态、是否启用、最新一轮验谱的每条留样新旧误差，以及结果是否仍新鲜。"""
    batch = get_batch(conn, batch_id)
    construction = batch["construction"]
    active_rows = active_cohort(conn, construction)
    holdout_rows = list_holdouts(conn, construction)
    current_active_hash = cohort_sha256(active_rows)
    current_holdout_hash = holdout_sha256(holdout_rows)

    round_row = latest_round(conn, batch_id)
    errors = []
    fresh = None
    if round_row is not None:
        errors = round_errors(conn, round_row["id"])
        if batch["status"] == "enabled":
            # 已启用批次已成为现用谱的一部分，不会再被重验；其结果作为历史记录长期有效
            fresh = True
        else:
            fresh = (
                round_row["status"] == "succeeded"
                and round_row["active_cohort_sha256"] == current_active_hash
                and round_row["holdout_set_sha256"] == current_holdout_hash
            )
    return {
        "batch": batch,
        "enabled": batch["status"] == "enabled",
        "latest_round": round_row,
        "holdout_errors": errors,
        "fresh": fresh,
        "active_cohort_sha256": current_active_hash,
        "holdout_set_sha256": current_holdout_hash,
    }
