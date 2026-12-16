"""Conservative request reservations. Unknown charges remain reserved."""

import asyncio
import time
from decimal import Decimal

from .errors import BudgetExceeded


class LocalGovernor:
    def __init__(self, spending_limit, requests_per_minute=60, tokens_per_minute=100_000):
        self.limit = Decimal(str(spending_limit))
        self.spent = Decimal(0)
        self.reservations = {}
        self.requests_per_minute = requests_per_minute
        self.tokens_per_minute = tokens_per_minute
        self.window = []
        self.lock = asyncio.Lock()

    async def reserve(self, request_id, amount, tokens):
        amount = Decimal(str(amount))
        async with self.lock:
            if request_id in self.reservations:
                raise BudgetExceeded("duplicate_request_reservation")
            now = time.monotonic()
            self.window = [(t, n) for t, n in self.window if now - t < 60]
            if len(self.window) >= self.requests_per_minute:
                raise BudgetExceeded("global_request_rate_limit")
            if sum(n for _, n in self.window) + tokens > self.tokens_per_minute:
                raise BudgetExceeded("global_token_rate_limit")
            if self.spent + sum(self.reservations.values()) + amount > self.limit:
                raise BudgetExceeded("api_spending_limit")
            self.reservations[request_id] = amount
            self.window.append((now, tokens))

    async def settle(self, request_id, actual):
        if actual is None:
            return  # Unknown usage or transport failure must not free the allowance.
        async with self.lock:
            reserved = self.reservations.pop(request_id)
            self.spent += Decimal(str(actual))
            if Decimal(str(actual)) > reserved:
                self.spent = max(self.spent, self.limit)
                raise BudgetExceeded("provider_exceeded_reserved_cost")
