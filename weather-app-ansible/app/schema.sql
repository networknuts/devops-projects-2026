CREATE TABLE IF NOT EXISTS weather_snapshots (
    country char(2) NOT NULL,
    postal_code varchar(12) NOT NULL,
    payload jsonb NOT NULL,
    fetched_at timestamptz NOT NULL,
    PRIMARY KEY (country, postal_code)
);
CREATE TABLE IF NOT EXISTS lookup_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    country char(2) NOT NULL,
    postal_code varchar(12) NOT NULL,
    source text NOT NULL CHECK (source IN ('provider', 'cache')),
    requested_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS lookup_events_requested_at_idx ON lookup_events (requested_at);
