from pr_review.agents.logic import LogicAgent


def test_logic_agent_prompt():
    agent = LogicAgent()
    assert "边界条件" in agent.system_prompt_template
    assert "竞态条件" in agent.system_prompt_template
    assert agent.name == "logic"
