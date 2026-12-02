from core.errors import DomainError


def describe(conn, study_id):
    study = conn.execute(
        """SELECT bend_studies.*,jobs.status,jobs.error,jobs.result FROM bend_studies
           JOIN jobs ON jobs.id=bend_studies.job_id WHERE bend_studies.id=%s""", (study_id,),
    ).fetchone()
    if not study:
        raise DomainError(404, "Bend reconstruction study not found")
    traces = conn.execute(
        "SELECT * FROM bend_reconstruction WHERE study_id=%s ORDER BY coupon_code", (study_id,)
    ).fetchall()
    return {"study": study, "reconstructions": traces}


def cohort(conn, construction):
    """接单时的现用谱：种子谱与已启用批次的谱，待验批次不参与重建。"""
    return conn.execute(
        """SELECT p.code,p.resistance FROM reference_bend_profiles p
           LEFT JOIN reference_batches b ON b.id=p.batch_id
           WHERE p.construction=%s
             AND (p.batch_id IS NULL OR b.status='enabled')
           ORDER BY p.code""",
        (construction,),
    ).fetchall()


def pinned_cohort(conn, codes):
    return [row["resistance"] for row in conn.execute(
        "SELECT resistance FROM reference_bend_profiles WHERE code=ANY(%s) ORDER BY code", (codes,)
    )]


def write_reconstruction(conn, study_id, pair, result):
    for i, coupon in enumerate(pair):
        conn.execute("INSERT INTO bend_reconstruction VALUES (%s,%s,%s,%s,%s)",
                     (study_id, coupon["code"], result["weights"][i], result["reconstructed"][i], result["rmse"][i]))
