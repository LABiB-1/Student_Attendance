CREATE TABLE IF NOT EXISTS students (
    student_id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    department TEXT NOT NULL,
    archived_at TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL DEFAULT 'Class attendance',
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    closed_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS one_open_session
    ON sessions ((1)) WHERE closed_at IS NULL;

CREATE TABLE IF NOT EXISTS attendance (
    session_id INTEGER NOT NULL REFERENCES sessions (id),
    student_id TEXT NOT NULL REFERENCES students (student_id),
    submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (session_id, student_id)
);

INSERT INTO students (student_id, name, department) VALUES
    ('DEMO001', 'Samira Khan', 'CSE'),
    ('DEMO002', 'Arif Rahman', 'CSE'),
    ('DEMO003', 'Nadia Islam', 'CSE')
ON CONFLICT (student_id) DO NOTHING;
