from chatbi.agent.prompts import AGENT_SYSTEM_PROMPT


def test_relative_time_uses_database_current_date():
    assert "CURDATE()" in AGENT_SYSTEM_PROMPT
    assert "MAX(order_date)" in AGENT_SYSTEM_PROMPT
    assert "明确要求" in AGENT_SYSTEM_PROMPT
