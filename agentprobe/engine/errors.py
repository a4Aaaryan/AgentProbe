class AgentError(Exception):
    pass


class ProviderError(Exception):
    pass


class RateLimited(ProviderError):
    """Temporary provider/local quota pressure, distinct from an exhausted budget."""

    def __init__(self, code, retry_after_seconds=None):
        self.code = code
        self.retry_after_seconds = retry_after_seconds
        super().__init__(code)


class InfrastructureError(Exception):
    pass


class BudgetExceeded(Exception):
    pass
