from core.errors import DomainError
from core.jobs import enqueue
from domain import bend_model, reference_validation_repo as repo

VALIDATION_JOB = "reference-batch-validation"


def _holdouts_or_409(conn, construction):
    holdouts = repo.list_holdouts(conn, construction)
    if not holdouts:
        raise DomainError(409, "Register holdout spectra before validating a reference batch")
    return holdouts


def _enqueue_round(conn, batch):
    """用当前现用谱与留样集合登记一轮验谱并排队。返回轮次与 job。"""
    construction = batch["construction"]
    holdouts = _holdouts_or_409(conn, construction)
    active_rows = repo.active_cohort(conn, construction)
    if len(active_rows) < 10:
        raise DomainError(409, "The paper family's active reference cohort is smaller than ten traces")

    previous = repo.latest_round(conn, batch["id"])
    round_no = 1 if previous is None else previous["round_no"] + 1
    active_hash = repo.cohort_sha256(active_rows)
    holdout_hash = repo.holdout_sha256(holdouts)
    job = enqueue(conn, VALIDATION_JOB, {"batch_id": batch["id"], "round_no": round_no})
    round_row = conn.execute(
        """INSERT INTO batch_validation_rounds
              (batch_id,job_id,round_no,status,active_cohort_sha256,holdout_set_sha256,
               active_profile_count,candidate_profile_count)
           VALUES (%s,%s,%s,'running',%s,%s,%s,%s) RETURNING *""",
        (batch["id"], job["id"], round_no, active_hash, holdout_hash,
         len(active_rows), len(active_rows) + repo.batch_profile_count(conn, batch["id"])),
    ).fetchone()
    return {"round": round_row, "job": job}


def register_batch(conn, body, actor):
    """登记一批新收参考谱：不入训，立即用当前现用谱安排验谱。"""
    if not body.profiles:
        raise DomainError(409, "A validation batch needs at least one profile")
    for profile in body.profiles:
        if max(profile.resistance) - min(profile.resistance) < 0.05:
            raise DomainError(409, "A flat reference is not a bend measurement")
    construction = body.construction
    _holdouts_or_409(conn, construction)
    # 先确认现用谱足以拟合，避免排队后才失败
    if len(repo.active_cohort(conn, construction)) < 10:
        raise DomainError(409, "The paper family's active reference cohort is smaller than ten traces")

    batch = conn.execute(
        "INSERT INTO reference_batches(construction,status,submitted_by) VALUES (%s,'validating',%s) RETURNING *",
        (construction, actor),
    ).fetchone()
    for profile in body.profiles:
        conn.execute(
            "INSERT INTO reference_bend_profiles(code,construction,resistance,batch_id) VALUES (%s,%s,%s,%s)",
            (profile.code, construction, profile.resistance, batch["id"]),
        )
    queued = _enqueue_round(conn, batch)
    return {"batch_id": batch["id"], "status": batch["status"], **queued}


def revalidate(conn, batch_id):
    """并入当前新版现用谱重新验谱（同纸族另一批先启用后调用）。"""
    batch = repo.get_batch(conn, batch_id, lock=True)
    if batch["status"] == "enabled":
        raise DomainError(409, "The batch is already enabled")
    if repo.running_round_exists(conn, batch_id):
        raise DomainError(409, "A validation round is still running")
    queued = _enqueue_round(conn, batch)
    return {"batch_id": batch_id, **queued}


def _evaluate(conn, batch_id, round_no):
    """worker 调用：同一现用谱基线分别拟合旧谱与新谱，对全部留样比较误差。"""
    batch = repo.get_batch(conn, batch_id)
    construction = batch["construction"]
    round_row = conn.execute(
        "SELECT * FROM batch_validation_rounds WHERE batch_id=%s AND round_no=%s FOR UPDATE",
        (batch_id, round_no),
    ).fetchone()
    if round_row is None or round_row["status"] != "running":
        raise DomainError(409, "Validation round is not runnable")

    active_rows = repo.active_cohort(conn, construction)
    holdout_rows = repo.list_holdouts(conn, construction)
    # 拟合前复核：验谱期间现用谱或留样集合若已变化，本轮直接作废，要求重验
    if repo.cohort_sha256(active_rows) != round_row["active_cohort_sha256"]:
        raise DomainError(409, "The active cohort changed during validation; re-run the validation")
    if repo.holdout_sha256(holdout_rows) != round_row["holdout_set_sha256"]:
        raise DomainError(409, "The holdout set changed during validation; re-run the validation")

    candidate_rows = active_rows + conn.execute(
        "SELECT code,resistance FROM reference_bend_profiles WHERE batch_id=%s ORDER BY code",
        (batch_id,),
    ).fetchall()
    holdout_signals = [row["resistance"] for row in holdout_rows]

    baseline = bend_model.reconstruct(
        [row["resistance"] for row in active_rows], holdout_signals,
    )
    candidate = bend_model.reconstruct(
        [row["resistance"] for row in candidate_rows], holdout_signals,
    )

    all_improved = True
    for holdout, old_rmse, new_rmse in zip(
        holdout_rows, baseline["rmse"], candidate["rmse"], strict=True
    ):
        old_rmse = round(float(old_rmse), 6)
        new_rmse = round(float(new_rmse), 6)
        improved = new_rmse <= old_rmse
        all_improved = all_improved and improved
        conn.execute(
            """INSERT INTO batch_holdout_errors(round_id,holdout_code,baseline_rmse,candidate_rmse,improved)
               VALUES (%s,%s,%s,%s,%s)""",
            (round_row["id"], holdout["code"], old_rmse, new_rmse, improved),
        )

    new_status = "passed" if all_improved else "rejected"
    conn.execute(
        "UPDATE reference_batches SET status=%s WHERE id=%s",
        (new_status, batch_id),
    )
    conn.execute(
        """UPDATE batch_validation_rounds
           SET status='succeeded', every_holdout_improved=%s, finished_at=now() WHERE id=%s""",
        (all_improved, round_row["id"]),
    )
    return {
        "batch_id": batch_id,
        "round_no": round_no,
        "every_holdout_improved": all_improved,
        "outcome": new_status,
        "holdouts": [
            {
                "code": row["code"],
                "baseline_rmse": round(float(old), 6),
                "candidate_rmse": round(float(new), 6),
            }
            for row, old, new in zip(
                holdout_rows, baseline["rmse"], candidate["rmse"], strict=True
            )
        ],
    }


def enable(conn, batch_id):
    """一次性切换现用谱：仅当最新一轮成功、全部留样误差未变大且结果仍新鲜。"""
    # 纸族级串行，保证同纸族两批的启用不会并发交错
    batch = repo.get_batch(conn, batch_id, lock=True)
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (batch["construction"],))
    construction = batch["construction"]

    if batch["status"] == "enabled":
        raise DomainError(409, "The batch is already enabled")
    round_row = repo.latest_round(conn, batch_id)
    if round_row is None or round_row["status"] != "succeeded" or not round_row["every_holdout_improved"]:
        raise DomainError(409, "The batch has no passing validation round")

    current_active_hash = repo.cohort_sha256(repo.active_cohort(conn, construction))
    current_holdout_hash = repo.holdout_sha256(repo.list_holdouts(conn, construction))
    if current_active_hash != round_row["active_cohort_sha256"]:
        raise DomainError(409, "The active cohort changed after validation; merge into the new active cohort and re-validate")
    if current_holdout_hash != round_row["holdout_set_sha256"]:
        raise DomainError(409, "The holdout set changed after validation; re-validate the batch")

    conn.execute(
        "UPDATE reference_batches SET status='enabled', enabled_at=now() WHERE id=%s",
        (batch_id,),
    )
    return repo.describe_batch(conn, batch_id)


def run_validation_job(conn, payload):
    return _evaluate(conn, payload["batch_id"], payload["round_no"])


def mark_validation_failed(conn, payload, detail):
    """验谱作业在 worker 中失败时收口：轮次置 failed、批次置 rejected，便于重验。"""
    batch_id = payload.get("batch_id")
    round_no = payload.get("round_no")
    if batch_id is None or round_no is None:
        return
    updated = conn.execute(
        """UPDATE batch_validation_rounds SET status='failed', finished_at=now()
           WHERE batch_id=%s AND round_no=%s AND status='running' RETURNING id""",
        (batch_id, round_no),
    ).fetchone()
    if updated is not None:
        conn.execute(
            "UPDATE reference_batches SET status='rejected' WHERE id=%s AND status='validating'",
            (batch_id,),
        )
