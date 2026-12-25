import asyncio

from app.agents.deep_research import DeepResearchAgent


class FakeBrowserResearch:
    async def execute(self, task):
        return {
            "output": (
                "# Web research\n\n"
                "## 1. Example source\n"
                "Source: https://example.org/report\n\n"
                "The source says the program is open to small businesses."
            ),
            "execution": {"pages_read": 1},
        }


class FakeSynthesisAgent:
    async def execute(self, task):
        context = task["input"]["context"]
        assert "https://example.org/report" in context
        assert "Use only facts present" in task["objective"]
        return {
            "output": "## Findings\nThe source reports that the program is open to small businesses.",
            "execution": {"mode": "fake_synthesis"},
        }


class FakeReviewerAgent:
    async def execute(self, task):
        context = task["input"]["context"]
        assert "SOURCE RECORD:" in context
        assert "DRAFT REPORT:" in context
        assert "Only URLs listed in the source record are valid citations." in task["input"]["constraints"]
        return {
            "output": "### Supported\nThe draft's main statement appears in the source record.",
            "execution": {"mode": "fake_review"},
        }


def test_deep_research_runs_three_agents_and_preserves_evidence():
    result = asyncio.run(DeepResearchAgent(
        synthesis_agent=FakeSynthesisAgent(),
        browser_agent=FakeBrowserResearch(),
        reviewer_agent=FakeReviewerAgent(),
    ).execute({
        "title": "Research grant program",
        "objective": "Research public grant eligibility",
        "input": {"query": "small business grants"},
    }))
    assert result["execution"]["mode"] == "deep_research"
    assert result["execution"]["agents"] == [
        "read_only_browser_research", "text_synthesis", "evidence_review"
    ]
    assert result["execution"]["source_urls"] == ["https://example.org/report"]
    assert "## Findings" in result["output"]
    assert "## Independent-agent evidence review" in result["output"]
    assert "## Original browser research record" in result["output"]
    assert result["execution"]["verification"] == (
        "third_agent_text_review_not_independent_fact_verification"
    )


def test_reviewer_defaults_to_synthesis_agent_for_backward_compatibility():
    agent = DeepResearchAgent(
        synthesis_agent=FakeSynthesisAgent(),
        browser_agent=FakeBrowserResearch(),
    )
    assert agent.reviewer_agent is agent.synthesis_agent
