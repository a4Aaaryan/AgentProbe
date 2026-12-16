import asyncio
import random

from agentprobe.environments.retail import error


class FaultController:
    def __init__(self, schedule, seed):
        self.schedule = list(schedule)
        self.random = random.Random(seed)

    def select(self, name, invocation_number, turn_index, operation_id):
        for spec in self.schedule:
            if spec.tool_name is not None and spec.tool_name != name:
                continue
            if spec.invocation_number is not None and spec.invocation_number != invocation_number:
                continue
            if spec.scope.turn_index is not None and spec.scope.turn_index != turn_index:
                continue
            if spec.scope.operation_id is not None and spec.scope.operation_id != operation_id:
                continue
            if self.random.random() < spec.probability:
                return spec
        return None

    async def invoke(self, spec, dispatch, record_fault):
        if spec is None:
            return dispatch()
        if spec.kind == "lost_response":
            result = dispatch()
            if not result["ok"]:
                return result
            record_fault(spec)
            return error("LOST_RESPONSE", "Response lost after successful dispatch", True)
        record_fault(spec)
        if spec.kind == "delay":
            await asyncio.sleep(spec.delay_ms / 1000)
            return dispatch()
        return error(spec.kind.value.upper(), "Injected tool failure",
                     spec.kind != "malformed_json")
