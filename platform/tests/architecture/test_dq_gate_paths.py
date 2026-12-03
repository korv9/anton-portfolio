"""The publish gate reads platform/orchestration/pipeline.yml: a moved file fails here, not in a
refresh's publish step (run 47129620501 stopped on platform/pipeline.yml)."""
from helpers.validation import dq_gate


def test_the_gate_finds_each_group_s_dbt_subjects():
    assert dq_gate.built_by("job-assistant") == {"job_assistant": False}
    assert dq_gate.targets("job-assistant") == ["job_assistant"]
