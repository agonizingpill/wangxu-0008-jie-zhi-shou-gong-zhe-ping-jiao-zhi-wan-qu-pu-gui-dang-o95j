-- 留样（验谱专用，永不进入训练/拟合的参考集合）
CREATE TABLE reference_holdouts (
    code text PRIMARY KEY,
    construction text NOT NULL CHECK (construction IN ('washi','mulberry')),
    resistance real[] NOT NULL CHECK (cardinality(resistance)=8 AND 0 <= ALL(resistance) AND 40 >= ALL(resistance)),
    registered_by bigint REFERENCES users(id),
    registered_at timestamptz NOT NULL DEFAULT now()
);

-- 新收参考谱以批次登记，未经检验不进入现用谱
CREATE TABLE reference_batches (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    construction text NOT NULL CHECK (construction IN ('washi','mulberry')),
    status text NOT NULL CHECK (status IN ('validating','passed','rejected','enabled')),
    submitted_by bigint NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    enabled_at timestamptz
);
CREATE INDEX reference_batches_construction_idx ON reference_batches(construction);

ALTER TABLE reference_bend_profiles ADD COLUMN batch_id bigint REFERENCES reference_batches(id);
CREATE INDEX reference_profiles_batch_idx ON reference_bend_profiles(batch_id);

-- 每一批的每一轮验谱（纸族现用谱变动后需要并入新版重验，故同批可有多轮）
CREATE TABLE batch_validation_rounds (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id bigint NOT NULL REFERENCES reference_batches(id),
    job_id bigint NOT NULL UNIQUE REFERENCES jobs(id),
    round_no integer NOT NULL CHECK (round_no >= 1),
    status text NOT NULL CHECK (status IN ('running','succeeded','failed')),
    -- 本轮拟合所基于的现用谱（不含本批）与留样集合的指纹；任一变化则本轮结果作废
    active_cohort_sha256 text NOT NULL,
    holdout_set_sha256 text NOT NULL,
    active_profile_count integer NOT NULL CHECK (active_profile_count >= 0),
    candidate_profile_count integer NOT NULL CHECK (candidate_profile_count > 0),
    every_holdout_improved boolean,
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    UNIQUE (batch_id, round_no)
);

-- 每轮验谱中每条留样在旧谱（现用谱）与新谱（现用谱+本批）下的重建误差
CREATE TABLE batch_holdout_errors (
    round_id bigint NOT NULL REFERENCES batch_validation_rounds(id),
    holdout_code text NOT NULL REFERENCES reference_holdouts(code),
    baseline_rmse real NOT NULL CHECK (baseline_rmse >= 0),
    candidate_rmse real NOT NULL CHECK (candidate_rmse >= 0),
    improved boolean NOT NULL,
    PRIMARY KEY (round_id, holdout_code)
);
