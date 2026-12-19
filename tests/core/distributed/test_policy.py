import pytest

from agentprobe.distributed.recovery import RecoveryPolicy


def test_recovery_bounds_and_backoff():
    policy = RecoveryPolicy()
    assert [policy.backoff(i) for i in (1, 2, 100000)] == [1, 2, 30]
    with pytest.raises(ValueError):
        RecoveryPolicy(lease_seconds=10, heartbeat_seconds=8)
    with pytest.raises(ValueError):
        RecoveryPolicy(max_attempts=0)
