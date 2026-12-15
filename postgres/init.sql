-- ==============================================================================
-- ACET-CloudScale | PostgreSQL Initialization Schema
-- ==============================================================================

CREATE TABLE IF NOT EXISTS lab_sessions (
    id SERIAL PRIMARY KEY,
    session_id VARCHAR(64) UNIQUE NOT NULL,
    student_id VARCHAR(64) NOT NULL,
    student_name VARCHAR(128) NOT NULL,
    department VARCHAR(64) NOT NULL DEFAULT 'CSE',
    lab_type VARCHAR(64) NOT NULL,
    container_image VARCHAR(128) NOT NULL,
    cpu_cores INTEGER NOT NULL DEFAULT 2,
    memory_mb INTEGER NOT NULL DEFAULT 2048,
    status VARCHAR(32) NOT NULL DEFAULT 'RUNNING',
    served_by_node VARCHAR(64) NOT NULL,
    access_url VARCHAR(256) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '2 hours')
);

CREATE INDEX IF NOT EXISTS idx_lab_sessions_student ON lab_sessions(student_id);
CREATE INDEX IF NOT EXISTS idx_lab_sessions_status ON lab_sessions(status);

CREATE TABLE IF NOT EXISTS exam_submissions (
    id SERIAL PRIMARY KEY,
    submission_id VARCHAR(64) UNIQUE NOT NULL,
    exam_code VARCHAR(64) NOT NULL,
    student_id VARCHAR(64) NOT NULL,
    question_id VARCHAR(64) NOT NULL,
    code_payload TEXT NOT NULL,
    language VARCHAR(32) NOT NULL DEFAULT 'python',
    execution_time_ms DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    score DOUBLE PRECISION NOT NULL DEFAULT 100.0,
    status VARCHAR(32) NOT NULL DEFAULT 'GRADED',
    served_by_node VARCHAR(64) NOT NULL,
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_exam_submissions_exam ON exam_submissions(exam_code);
CREATE INDEX IF NOT EXISTS idx_exam_submissions_student ON exam_submissions(student_id);

CREATE TABLE IF NOT EXISTS audit_logs (
    id SERIAL PRIMARY KEY,
    event_id VARCHAR(64) UNIQUE NOT NULL,
    source VARCHAR(64) NOT NULL,
    severity VARCHAR(24) NOT NULL DEFAULT 'INFO',
    action VARCHAR(64) NOT NULL,
    target_node VARCHAR(64),
    summary TEXT NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at DESC);

CREATE TABLE IF NOT EXISTS ai_telemetry_events (
    id SERIAL PRIMARY KEY,
    event_id VARCHAR(64) UNIQUE NOT NULL,
    anomaly_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    predicted_rps DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    current_rps DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    avg_cpu_utilization DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    avg_mem_utilization DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    p95_latency_ms DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    error_rate_5xx DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    active_nodes INTEGER NOT NULL DEFAULT 3,
    recommended_action VARCHAR(64) NOT NULL,
    executed_action VARCHAR(64) NOT NULL,
    root_cause_analysis TEXT NOT NULL,
    llm_provider VARCHAR(32) NOT NULL DEFAULT 'heuristic',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ai_telemetry_created ON ai_telemetry_events(created_at DESC);
