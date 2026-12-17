CREATE TABLE IF NOT EXISTS techniques (
    id uuid PRIMARY KEY,
    revision integer NOT NULL DEFAULT 1,
    tested boolean NOT NULL DEFAULT false,
    status text NOT NULL DEFAULT 'needs-correction'
);
CREATE TABLE IF NOT EXISTS revisions (
    technique_id uuid REFERENCES techniques ON DELETE CASCADE,
    revision integer NOT NULL,
    draft jsonb NOT NULL,
    PRIMARY KEY (technique_id, revision)
);

CREATE TABLE IF NOT EXISTS excerpts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    video_id text NOT NULL,
    name text NOT NULL,
    start_ms bigint NOT NULL,
    end_ms bigint NOT NULL,
    frame_ms bigint NOT NULL,
    status text NOT NULL DEFAULT 'queued',
    error text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS active_excerpt ON excerpts(video_id, start_ms, end_ms, frame_ms)
    WHERE status IN ('queued','running','completed');
