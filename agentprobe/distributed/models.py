"""Internal queue schema, independent of the frozen evaluator wire contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agentprobe.contracts import EvaluationCase, RunConfig
from agentprobe.environments.retail import TOOLS, validate_state
from agentprobe.provenance import fingerprint


def task_identity(batch_id, case_id, agent_config_id, configuration_fingerprint, repetition_index):
    return fingerprint({"identity_version": "logical-task-v1", "batch_id": batch_id,
                        "case_id": case_id, "agent_config_id": agent_config_id,
                        "configuration_fingerprint": configuration_fingerprint,
                        "repetition_index": repetition_index})


class TaskSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["distributed-1"] = "distributed-1"
    task_id: str
    batch_id: str = Field(min_length=1, max_length=200)
    case: EvaluationCase
    base_config: RunConfig
    configuration_fingerprint: str
    repetition_index: int = Field(ge=0)
    agent: Literal["reference"] = "reference"

    @model_validator(mode="after")
    def validate_identity_and_offline_mode(self):
        config = self.base_config
        if config.provider != "offline" or config.allow_paid or config.api_spending_limit is not None:
            raise ValueError("paid/provider-backed distributed execution is disabled")
        expected = fingerprint(config.model_dump(mode="json"))
        if self.configuration_fingerprint != expected:
            raise ValueError("configuration fingerprint mismatch")
        if self.task_id != task_identity(self.batch_id, self.case.case_id, config.agent_config_id,
                                         expected, self.repetition_index):
            raise ValueError("logical task identity mismatch")
        if self.case.domain != "retail" or not set(self.case.available_tools) <= set(TOOLS):
            raise ValueError("unsupported distributed environment/tools")
        validate_state(self.case.initial_state)
        return self

    def execution_config(self, attempt_id, generation, worker_id):
        config = self.base_config.model_copy(deep=True)
        config.seed += self.repetition_index
        config.metadata["distributed"] = {"batch_id": self.batch_id, "logical_task_id": self.task_id,
                                          "configuration_fingerprint": self.configuration_fingerprint,
                                          "repetition_index": self.repetition_index, "attempt_id": attempt_id,
                                          "generation": generation, "worker_id": worker_id}
        return config


def make_tasks(batch_id, cases, config, repeats=1):
    if repeats < 1 or not cases or len({c.case_id for c in cases}) != len(cases):
        raise ValueError("nonempty unique cases and positive repeats are required")
    config = config.model_copy(deep=True)
    config.metadata["provenance"] = {"dataset_fingerprint": fingerprint([c.model_dump(mode="json") for c in cases]),
                                     "dataset_fingerprint_scope": "complete_input_dataset"}
    config_hash = fingerprint(config.model_dump(mode="json"))
    return [TaskSpec(task_id=task_identity(batch_id, case.case_id, config.agent_config_id, config_hash, repetition),
                     batch_id=batch_id, case=case, base_config=config,
                     configuration_fingerprint=config_hash, repetition_index=repetition)
            for case in cases for repetition in range(repeats)]
