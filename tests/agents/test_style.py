from pr_review.agents.style import StyleAgent


def test_style_agent_prompt():
    agent = StyleAgent()
    assert "可读性" in agent.system_prompt_template
    assert "重复" in agent.system_prompt_template
    assert agent.name == "style"
