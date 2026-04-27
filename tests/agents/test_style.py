from pr_review.agents.style import StyleAgent


def test_style_agent_prompt():
    agent = StyleAgent()
    assert "readability" in agent.system_prompt_template
    assert "duplication" in agent.system_prompt_template
    assert agent.name == "style"
