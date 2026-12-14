-- Historico de rodadas: o resultado de cada run (RunStats) para a tela de status.
-- Reversivel: DROP TABLE radar_runs.
CREATE TABLE IF NOT EXISTS radar_runs (
    id BIGSERIAL PRIMARY KEY,
    started_at TIMESTAMP NOT NULL,
    finished_at TIMESTAMP NOT NULL DEFAULT NOW(),
    dry_run BOOLEAN NOT NULL DEFAULT FALSE,
    stats JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS idx_radar_runs_finished_at ON radar_runs(finished_at DESC);
