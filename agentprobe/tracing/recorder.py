import time
from datetime import datetime, timezone

from agentprobe.contracts import TraceEvent


class Clock:
    def monotonic(self):
        return time.monotonic()

    def now(self):
        return datetime.now(timezone.utc)


class Recorder:
    def __init__(self, run_id, case_id, clock=None):
        self.run_id, self.case_id = run_id, case_id
        self.clock = clock or Clock()
        self.started = self.clock.monotonic()
        self.events = []
        self.turn_index = None
        self.operation_id = None

    def elapsed(self):
        return max(0.0, (self.clock.monotonic() - self.started) * 1000)

    def emit(self, event_type, **fields):
        index = len(self.events)
        event = TraceEvent(run_id=self.run_id, case_id=self.case_id,
                           event_id=f"{self.run_id}:{index}", sequence_number=index,
                           turn_index=self.turn_index, operation_id=self.operation_id,
                           event_type=event_type, timestamp=self.clock.now(),
                           elapsed_ms=self.elapsed(), **fields)
        self.events.append(event)
        return event
