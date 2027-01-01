CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY, identity TEXT UNIQUE NOT NULL,
    subject TEXT UNIQUE, active INTEGER NOT NULL CHECK (active IN (0, 1))
);
CREATE TABLE IF NOT EXISTS sessions (
    sid TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    expires BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS limits (
    bucket TEXT, key_hash TEXT, hits INTEGER NOT NULL, expires BIGINT NOT NULL,
    PRIMARY KEY(bucket, key_hash)
);
CREATE INDEX IF NOT EXISTS limit_expiry ON limits(expires);
CREATE INDEX IF NOT EXISTS session_owner ON sessions(owner);
CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
