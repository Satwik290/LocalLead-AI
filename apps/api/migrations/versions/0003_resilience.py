"""Retries wait their turn, and a replayed step cannot record an event twice."""

from alembic import op

revision = "0003"
down_revision = "0002"

WAITED = "AND (j.run_after IS NULL OR j.run_after <= now())"


def _claim_job(extra: str) -> str:
    return f"""
        CREATE OR REPLACE FUNCTION claim_job(worker text, lease_seconds int)
        RETURNS TABLE (job_id uuid, workspace_id uuid, attempts int)
        LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
            UPDATE jobs SET status = 'RUNNING', lease_owner = worker,
                   lease_expires_at = now() + make_interval(secs => lease_seconds),
                   attempts = jobs.attempts + 1
             WHERE jobs.id = (
                    SELECT j.id FROM jobs j JOIN executions e ON e.id = j.execution_id
                     WHERE e.status IN ('QUEUED', 'RUNNING')
                       AND (j.status = 'QUEUED'
                            OR (j.status = 'RUNNING' AND j.lease_expires_at < now()))
                       {extra}
                     ORDER BY j.created_at, j.id
                     FOR UPDATE OF j SKIP LOCKED LIMIT 1)
            RETURNING jobs.id, jobs.workspace_id, jobs.attempts
        $$
        """


def upgrade() -> None:
    op.execute("ALTER TABLE jobs ADD COLUMN run_after timestamptz")
    op.execute("ALTER TABLE run_events ADD COLUMN key text")
    op.create_unique_constraint(
        "uq_run_events_execution_id_key", "run_events", ["execution_id", "key"]
    )
    op.execute(_claim_job(WAITED))


def downgrade() -> None:
    op.execute(_claim_job(""))
    op.drop_constraint("uq_run_events_execution_id_key", "run_events")
    op.execute("ALTER TABLE run_events DROP COLUMN key")
    op.execute("ALTER TABLE jobs DROP COLUMN run_after")
