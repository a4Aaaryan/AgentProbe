"""Internal recovery policy; these settings do not change evaluator contracts."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RecoveryPolicy:
    lease_seconds: float = 30
    heartbeat_seconds: float = 8
    max_attempts: int = 3
    retry_base_seconds: float = 1
    retry_cap_seconds: float = 30
    reconcile_seconds: float = 5
    republish_seconds: float = 30
    pending_idle_ms: int = 1000
    service_retries: int = 3

    def __post_init__(self):
        if (self.lease_seconds <= 0 or not 0 < self.heartbeat_seconds < self.lease_seconds / 2
                or self.max_attempts < 1 or self.retry_base_seconds <= 0
                or self.retry_cap_seconds < self.retry_base_seconds
                or self.reconcile_seconds <= 0 or self.republish_seconds <= 0
                or self.pending_idle_ms < 1 or self.service_retries < 1):
            raise ValueError("invalid distributed recovery policy")

    def backoff(self, attempt):
        return min(self.retry_cap_seconds, self.retry_base_seconds * 2 ** min(attempt - 1, 20))
