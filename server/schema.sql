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
CREATE TABLE IF NOT EXISTS analyses (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    video_id text NOT NULL,
    name text NOT NULL,
    start_ms bigint NOT NULL,
    end_ms bigint NOT NULL,
    instructor text NOT NULL DEFAULT '',
    focus text NOT NULL DEFAULT '',
    mode text NOT NULL,
    status text NOT NULL DEFAULT 'preparing',
    error text,
    transcript jsonb,
    result jsonb,
    drafts uuid[] NOT NULL DEFAULT '{}',
    runner text,
    lease_until timestamptz,
    published_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
-- A manual chapter can span several independent sections. Keep its original bounds.
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS chapter_start_ms bigint;
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS chapter_end_ms bigint;
CREATE INDEX IF NOT EXISTS chapter_history ON analyses(video_id,chapter_start_ms,chapter_end_ms,created_at)
    WHERE chapter_start_ms IS NOT NULL;
CREATE TABLE IF NOT EXISTS runner_seen (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    seen_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS privacy (
    path text PRIMARY KEY,
    mode text NOT NULL CHECK (mode IN ('local-only','transcript-only','transcript-stills'))
);
CREATE UNIQUE INDEX IF NOT EXISTS active_excerpt ON excerpts(video_id, start_ms, end_ms, frame_ms)
    WHERE status IN ('queued','running','completed');

-- Automatic analysis of whole videos and folders.
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'section';
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS run_id uuid;
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS section_index integer;
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS attempts integer NOT NULL DEFAULT 0;
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS progress integer;
CREATE TABLE IF NOT EXISTS requests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    path text NOT NULL,
    focus text NOT NULL DEFAULT '',
    instructor text NOT NULL DEFAULT '',
    again boolean NOT NULL DEFAULT false,
    status text NOT NULL DEFAULT 'active',
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE IF NOT EXISTS video_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id uuid NOT NULL REFERENCES requests ON DELETE CASCADE,
    position integer NOT NULL,
    video_id text NOT NULL,
    name text NOT NULL,
    mode text NOT NULL,
    status text NOT NULL DEFAULT 'queued',
    error text,
    drafts uuid[] NOT NULL DEFAULT '{}',
    published_at timestamptz,
    retry_of uuid
);
CREATE TABLE IF NOT EXISTS transcripts (
    video_id text PRIMARY KEY,
    name text NOT NULL,
    segments jsonb NOT NULL,
    duration_ms bigint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS video_meta (
    video_id text PRIMARY KEY,
    duration_ms bigint NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key text PRIMARY KEY,
    value text NOT NULL
);
-- One active run per video across all requests (two simultaneous requests cannot both queue it).
CREATE UNIQUE INDEX IF NOT EXISTS one_active_run ON video_runs(video_id)
    WHERE status IN ('queued','transcribing','transcribed','analyzing');
-- Plain-language activity per request; `data` keeps structured details.
CREATE TABLE IF NOT EXISTS events (
    id bigserial PRIMARY KEY,
    request_id uuid REFERENCES requests ON DELETE CASCADE,
    run_id uuid,
    analysis_id uuid,
    at timestamptz NOT NULL DEFAULT clock_timestamp(),
    kind text NOT NULL,
    message text NOT NULL,
    data jsonb
);
CREATE INDEX IF NOT EXISTS events_by_request ON events(request_id, id);
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS claimed_at timestamptz;
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS finished_at timestamptz;
-- Combined guides: groups of versions of the same technique.
CREATE TABLE IF NOT EXISTS groups (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL,
    role text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE techniques ADD COLUMN IF NOT EXISTS origin text NOT NULL DEFAULT 'owner';
ALTER TABLE techniques ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'version';
ALTER TABLE techniques ADD COLUMN IF NOT EXISTS group_id uuid REFERENCES groups ON DELETE SET NULL;
ALTER TABLE techniques ADD COLUMN IF NOT EXISTS written_from jsonb;
-- Versions the owner split out of a group never rejoin it automatically.
CREATE TABLE IF NOT EXISTS splits (
    group_id uuid NOT NULL REFERENCES groups ON DELETE CASCADE,
    source text NOT NULL,
    name_key text NOT NULL,
    PRIMARY KEY (group_id, source, name_key)
);
-- Answered suggestions, by normalized name keys (sorted), never suggested again.
CREATE TABLE IF NOT EXISTS pairs (
    a text NOT NULL,
    b text NOT NULL,
    answer text NOT NULL,
    PRIMARY KEY (a, b)
);
CREATE TABLE IF NOT EXISTS suggestions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    technique_a uuid NOT NULL REFERENCES techniques ON DELETE CASCADE,
    technique_b uuid NOT NULL REFERENCES techniques ON DELETE CASCADE,
    score real NOT NULL,
    status text NOT NULL DEFAULT 'open',
    verdict text,
    reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (technique_a, technique_b)
);
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS payload jsonb;
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS target_id uuid;
CREATE UNIQUE INDEX IF NOT EXISTS one_combined_per_group ON techniques(group_id)
    WHERE kind = 'combined';

CREATE TABLE IF NOT EXISTS video_previews (
    video_id text PRIMARY KEY,
    name text NOT NULL,
    status text NOT NULL DEFAULT 'queued',
    touched timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Basic indexing never queues an analysis. Keep the last published index during a rescan.
CREATE TABLE IF NOT EXISTS chapter_indexes (
    video_id text PRIMARY KEY,
    name text NOT NULL,
    queued_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    attempt uuid NOT NULL DEFAULT gen_random_uuid(),
    status text NOT NULL DEFAULT 'queued',
    stage text NOT NULL DEFAULT '',
    error text,
    duration_ms bigint,
    revision integer NOT NULL DEFAULT 0,
    chapters jsonb NOT NULL DEFAULT '[]',
    candidates jsonb NOT NULL DEFAULT '[]',
    edited boolean NOT NULL DEFAULT false,
    review boolean NOT NULL DEFAULT false,
    profile text,
    signatures bytea,
    examples jsonb NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS chapter_images (
    video_id text REFERENCES chapter_indexes ON DELETE CASCADE,
    start_ms bigint NOT NULL,
    jpeg bytea NOT NULL,
    PRIMARY KEY (video_id, start_ms)
);
CREATE TABLE IF NOT EXISTS chapter_profiles (
    name text PRIMARY KEY,
    version integer NOT NULL DEFAULT 1,
    examples jsonb NOT NULL DEFAULT '[]'
);

-- Instructionals group the parts of videos the owner chose, with the guides made from them.
CREATE TABLE IF NOT EXISTS instructionals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL,
    instructor text NOT NULL DEFAULT '',
    summary text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
-- Parts follow the video file and the time, never a chapter row, so re-indexing cannot break them.
CREATE TABLE IF NOT EXISTS instructional_parts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    instructional_id uuid NOT NULL REFERENCES instructionals ON DELETE CASCADE,
    video_id text NOT NULL,
    name text NOT NULL,
    title text NOT NULL,
    start_ms bigint NOT NULL,
    end_ms bigint NOT NULL,
    position integer NOT NULL,
    UNIQUE (instructional_id, video_id, start_ms, end_ms)
);
CREATE TABLE IF NOT EXISTS instructional_guides (
    instructional_id uuid NOT NULL REFERENCES instructionals ON DELETE CASCADE,
    technique_id uuid NOT NULL REFERENCES techniques ON DELETE CASCADE,
    part_id uuid REFERENCES instructional_parts ON DELETE SET NULL,
    origin text NOT NULL CHECK (origin IN ('auto', 'manual', 'detached')),
    PRIMARY KEY (instructional_id, technique_id)
);

-- The flow chart of an instructional: boxes (positions, situations, techniques) and arrows.
-- technique_id has no foreign key on purpose: a deleted guide leaves a readable "guide removed" box.
CREATE TABLE IF NOT EXISTS instructional_boxes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    instructional_id uuid NOT NULL REFERENCES instructionals ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('position', 'situation', 'technique')),
    label text NOT NULL,
    technique_id uuid,
    x double precision NOT NULL DEFAULT 0,
    y double precision NOT NULL DEFAULT 0,
    status text NOT NULL DEFAULT 'accepted' CHECK (status IN ('suggested', 'accepted', 'edited')),
    evidence jsonb NOT NULL DEFAULT '[]',
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE IF NOT EXISTS instructional_arrows (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    instructional_id uuid NOT NULL REFERENCES instructionals ON DELETE CASCADE,
    from_box uuid NOT NULL REFERENCES instructional_boxes ON DELETE CASCADE,
    to_box uuid NOT NULL REFERENCES instructional_boxes ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('leads-to', 'alternative', 'counter', 'prerequisite')),
    label text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'accepted' CHECK (status IN ('suggested', 'accepted', 'edited')),
    evidence jsonb NOT NULL DEFAULT '[]',
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (from_box <> to_box),
    UNIQUE (from_box, to_box, kind)
);

-- Suggested links. A suggestion remembers the names it was proposed under, so renaming it does
-- not bring it back, and deleted items are remembered so they are never suggested again.
ALTER TABLE instructional_boxes ADD COLUMN IF NOT EXISTS suggested_keys text[] NOT NULL DEFAULT '{}';
CREATE TABLE IF NOT EXISTS instructional_rejections (
    instructional_id uuid NOT NULL REFERENCES instructionals ON DELETE CASCADE,
    key text NOT NULL,
    PRIMARY KEY (instructional_id, key)
);

-- A short text about an instructional, written by Codex and editable by the owner.
-- "previous" holds the version the last rewrite replaced.
CREATE TABLE IF NOT EXISTS instructional_essays (
    instructional_id uuid PRIMARY KEY REFERENCES instructionals ON DELETE CASCADE,
    current jsonb NOT NULL,
    previous jsonb
);

-- The owner's questions about an instructional. "answer" is null until Codex has replied.
CREATE TABLE IF NOT EXISTS instructional_questions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    instructional_id uuid NOT NULL REFERENCES instructionals ON DELETE CASCADE,
    question text NOT NULL,
    job_id uuid,
    answer jsonb,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Turning a folder into an instructional: index, create, then queue the chapter analyses.
CREATE TABLE IF NOT EXISTS instructional_builds (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL,
    instructor text NOT NULL DEFAULT '',
    focus text NOT NULL DEFAULT '',
    videos jsonb NOT NULL,
    max_calls integer NOT NULL,
    status text NOT NULL DEFAULT 'indexing' CHECK (status IN ('indexing', 'done', 'failed')),
    note text,
    instructional_id uuid REFERENCES instructionals ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Which AI does the work. Everything before this was Codex.
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS ai text NOT NULL DEFAULT 'codex'
    CHECK (ai IN ('codex', 'claude'));
ALTER TABLE requests ADD COLUMN IF NOT EXISTS ai text NOT NULL DEFAULT 'codex'
    CHECK (ai IN ('codex', 'claude'));
ALTER TABLE instructional_builds ADD COLUMN IF NOT EXISTS ai text NOT NULL DEFAULT 'codex'
    CHECK (ai IN ('codex', 'claude'));
ALTER TABLE runner_seen ADD COLUMN IF NOT EXISTS ais text[] NOT NULL DEFAULT '{codex}';

-- Titles proposed by an AI, waiting for the owner. One set per video; a new run replaces it.
CREATE TABLE IF NOT EXISTS title_proposals (
    video_id text PRIMARY KEY REFERENCES chapter_indexes ON DELETE CASCADE,
    proposals jsonb NOT NULL,
    ai text NOT NULL
);

-- Problems the owner looked for help with, across the whole library.
CREATE TABLE IF NOT EXISTS library_searches (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    problem text NOT NULL,
    job_id uuid,
    answer jsonb,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
