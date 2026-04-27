from pr_review.agents.logic import LogicAgent


def test_logic_agent_prompt():
    agent = LogicAgent()
    assert "edge cases" in agent.system_prompt_template
    assert "race conditions" in agent.system_prompt_template
    assert agent.name == "logic"
