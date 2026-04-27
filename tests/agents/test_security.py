from pr_review.agents.security import SecurityAgent


def test_security_agent_prompt():
    agent = SecurityAgent()
    assert "SQL" in agent.system_prompt_template
    assert "XSS" in agent.system_prompt_template
    assert "injection" in agent.system_prompt_template
    assert agent.name == "security"
