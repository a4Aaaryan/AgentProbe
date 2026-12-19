"""Transactional, advisory-lock protected upgrades from the deployed 7A schema."""

MIGRATIONS = {2: """
ALTER TABLE agentprobe_dist_schema DROP CONSTRAINT agentprobe_dist_schema_version_check;
ALTER TABLE agentprobe_dist_schema ADD CHECK (version>=1);
ALTER TABLE agentprobe_tasks DROP CONSTRAINT agentprobe_tasks_state_check;
ALTER TABLE agentprobe_tasks ADD CHECK (state IN ('pending','running','completed','exhausted'));
ALTER TABLE agentprobe_tasks ADD COLUMN lease_until TIMESTAMPTZ;
ALTER TABLE agentprobe_tasks ADD COLUMN retry_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp();
ALTER TABLE agentprobe_tasks ADD COLUMN max_attempts INT CHECK (max_attempts>=1);
ALTER TABLE agentprobe_attempts ADD COLUMN diagnostics JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE agentprobe_attempts ADD COLUMN evidence JSONB;
CREATE INDEX agentprobe_recovery_idx ON agentprobe_tasks(state,lease_until,retry_at);
UPDATE agentprobe_tasks SET lease_until=clock_timestamp() WHERE state='running';
UPDATE agentprobe_dist_schema SET version=2;
"""}


async def migrate(connection, initial_schema):
    await connection.execute("SELECT pg_advisory_xact_lock(729414735)")
    exists = await (await connection.execute("SELECT to_regclass('agentprobe_dist_schema') AS name")).fetchone()
    if exists["name"] is None:
        await connection.execute(initial_schema, prepare=False)
    row = await (await connection.execute("SELECT MAX(version) AS version FROM agentprobe_dist_schema")).fetchone()
    version = row["version"]
    if version is None or version < 1 or version > max(MIGRATIONS):
        raise ValueError("unsupported distributed schema version")
    for target, sql in sorted(MIGRATIONS.items()):
        if target > version:
            await connection.execute(sql, prepare=False)
