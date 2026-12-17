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
