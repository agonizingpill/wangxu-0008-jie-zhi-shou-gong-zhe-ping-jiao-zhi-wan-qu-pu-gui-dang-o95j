from domain.bend_fixtures import mixed


def seed(conn):
    for material, multiplier in (("washi", 1), ("mulberry", 1.25)):
        for i in range(14):
            profile = mixed(multiplier * (0.4 + (i % 6) * 0.4), multiplier * (0.3 + (i % 4) * 0.65))
            conn.execute("INSERT INTO reference_bend_profiles VALUES (%s,%s,%s,NULL) ON CONFLICT DO NOTHING",
                         (f"{material.upper()}-ARC-{i:02}", material, profile))
        # 验谱留样：单独登记，永不进入拟合
        for i in range(3):
            holdout = mixed(multiplier * (0.55 + i * 0.35), multiplier * (0.45 + (i % 2) * 0.55))
            conn.execute(
                """INSERT INTO reference_holdouts(code,construction,resistance)
                   VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""",
                (f"{material.upper()}-HOLD-{i:02}", material, holdout),
            )
    edition = conn.execute(
        """INSERT INTO screen_editions(accession,edition,workshop,construction)
           VALUES ('SCREEN-K17',1,'青槐装裱室','washi')
           ON CONFLICT DO NOTHING RETURNING id"""
    ).fetchone()
    if edition is None:
        edition = conn.execute("SELECT id FROM screen_editions WHERE accession='SCREEN-K17' AND edition=1").fetchone()
    for side, profile in (("left", mixed(1.2, 1.1)), ("right", mixed(1.15, 1.2))):
        conn.execute(
            """INSERT INTO bend_coupons(code,edition_id,side,cycle,resistance)
               VALUES (%s,%s,%s,8,%s) ON CONFLICT DO NOTHING""",
            (f"K17-{side.upper()}-08", edition["id"], side, profile),
        )
