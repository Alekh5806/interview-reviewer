CREATE TABLE attempts (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL REFERENCES accounts(id),
    creation_key TEXT NOT NULL,
    skills TEXT NOT NULL,
    persona TEXT NOT NULL CHECK (persona IN ('Formal', 'Friendly')),
    state TEXT NOT NULL CHECK (state IN ('setup', 'active', 'submitted', 'awaiting_evaluation',
                                         'complete', 'grading_failed', 'abandoned')),
    created_at BIGINT NOT NULL,
    updated_at BIGINT NOT NULL,
    submitted_at BIGINT,
    expires_at BIGINT,
    UNIQUE(owner, creation_key)
);
CREATE INDEX attempts_by_owner ON attempts(owner, created_at DESC, id DESC);
CREATE INDEX attempts_expiry ON attempts(expires_at);

CREATE TABLE questions (
    id TEXT PRIMARY KEY,
    attempt_id TEXT NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position > 0),
    prompt TEXT NOT NULL,
    reference_answer TEXT NOT NULL,
    kind TEXT NOT NULL,
    draft TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
    UNIQUE(attempt_id, position),
    UNIQUE(attempt_id, id)
);

CREATE TABLE submissions (
    question_id TEXT PRIMARY KEY,
    attempt_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('answer', 'skip')),
    answer TEXT,
    received_at BIGINT NOT NULL,
    UNIQUE(attempt_id, request_id),
    FOREIGN KEY(attempt_id, question_id) REFERENCES questions(attempt_id, id) ON DELETE CASCADE,
    CHECK ((action = 'answer' AND answer IS NOT NULL AND length(answer) > 0)
        OR (action = 'skip' AND answer IS NULL))
);

CREATE TABLE grading_jobs (
    question_id TEXT PRIMARY KEY REFERENCES submissions(question_id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('pending', 'complete', 'failed')),
    feedback TEXT
);
CREATE INDEX jobs_by_status ON grading_jobs(status);
