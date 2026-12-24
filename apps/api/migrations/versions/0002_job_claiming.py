"""Let the worker find its next job before it knows the workspace."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    # The claim function runs as ll_owner; these rules apply to that role only.
    op.execute("CREATE POLICY claimer ON jobs TO ll_owner USING (true) WITH CHECK (true)")
    op.execute("CREATE POLICY claimer_reads ON executions FOR SELECT TO ll_owner USING (true)")
    op.execute(
        """
        CREATE FUNCTION claim_job(worker text, lease_seconds int)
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
                     ORDER BY j.created_at, j.id
                     FOR UPDATE OF j SKIP LOCKED LIMIT 1)
            RETURNING jobs.id, jobs.workspace_id, jobs.attempts
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION claim_job(text, int) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION claim_job(text, int) TO ll_worker")


def downgrade() -> None:
    op.execute("DROP FUNCTION claim_job(text, int)")
    op.execute("DROP POLICY claimer ON jobs")
    op.execute("DROP POLICY claimer_reads ON executions")
