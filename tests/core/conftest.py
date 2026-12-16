import json
from pathlib import Path

import pytest

from agentprobe.contracts import EvaluationCase, Permissions
from agentprobe.environments.retail import TOOLS


@pytest.fixture
def state():
    return json.loads((Path(__file__).parents[2] / "docs/core/examples/state.json").read_text())


@pytest.fixture
def permissions():
    return Permissions(retailer_ids=["retailer-1"], allowed_tools=list(TOOLS))


@pytest.fixture
def case(state, permissions):
    return EvaluationCase(case_id="core-1", dataset_version="core-v1", category="execution",
                          scenario_family="core-fixture", user_turns=[{"user_text": "Order notebooks"}],
                          initial_state=state, available_tools=list(TOOLS), permissions=permissions)


@pytest.fixture
def order_args():
    return {"retailer_id": "retailer-1", "items": [{"product_id": "product-1", "quantity": 2}],
            "idempotency_key": "op-1"}
