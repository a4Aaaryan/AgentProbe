"""Conservative request reservations. Unknown charges remain reserved."""

import asyncio
import time
import math
from decimal import Decimal

from .errors import BudgetExceeded, RateLimited


class LocalGovernor:
    def __init__(self, spending_limit, requests_per_minute=60, tokens_per_minute=100_000,
                 max_wait_seconds=60.0, *, clock=time.monotonic, sleep=asyncio.sleep):
        if (not math.isfinite(float(spending_limit)) or spending_limit < 0
                or requests_per_minute <= 0 or tokens_per_minute <= 0
                or not math.isfinite(max_wait_seconds) or max_wait_seconds < 0):
            raise ValueError("invalid spending/rate limits")
        self.limit = Decimal(str(spending_limit))
        self.spent = Decimal(0)
        self.reservations = {}
        self.requests_per_minute = requests_per_minute
        self.tokens_per_minute = tokens_per_minute
        self.window = []
        self.max_wait_seconds = max_wait_seconds
        self.clock, self.sleep = clock, sleep
        self.lock = asyncio.Lock()

    async def reserve(self, request_id, amount, tokens):
        amount = Decimal(str(amount))
        if not amount.is_finite() or amount < 0 or type(tokens) is not int or tokens <= 0:
            raise ValueError("invalid request reservation")
        if tokens > self.tokens_per_minute:
            raise RateLimited("request_exceeds_token_rate_capacity")
        started = self.clock()
        while True:
            async with self.lock:
                if request_id in self.reservations:
                    raise BudgetExceeded("duplicate_request_reservation")
                now = self.clock()
                self.window = [(t, n, key) for t, n, key in self.window if now - t < 60]
                if self.spent + sum(self.reservations.values()) + amount > self.limit:
                    raise BudgetExceeded("api_spending_limit")
                limited = (len(self.window) >= self.requests_per_minute
                           or sum(n for _, n, _ in self.window) + tokens > self.tokens_per_minute)
                if not limited:
                    self.reservations[request_id] = amount
                    self.window.append((now, tokens, request_id))
                    return
                wait = max(.001, self.window[0][0] + 60 - now)
                if now - started + wait > self.max_wait_seconds:
                    raise RateLimited("local_rate_limit", retry_after_seconds=wait)
            # Never hold the lock while waiting. Engine timeout/cancellation still applies.
            await self.sleep(wait)

    async def settle(self, request_id, actual, actual_tokens=None):
        if actual is None:
            return  # Unknown usage or transport failure must not free the allowance.
        async with self.lock:
            if actual_tokens is not None:
                self.window = [(t, actual_tokens if key == request_id else n, key)
                               for t, n, key in self.window]
            reserved = self.reservations.pop(request_id)
            self.spent += Decimal(str(actual))
            if Decimal(str(actual)) > reserved:
                self.spent = max(self.spent, self.limit)
                raise BudgetExceeded("provider_exceeded_reserved_cost")
