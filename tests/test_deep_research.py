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


def test_deep_research_coordinates_browser_and_synthesis_agents():
    result = asyncio.run(DeepResearchAgent(
        synthesis_agent=FakeSynthesisAgent(),
        browser_agent=FakeBrowserResearch(),
    ).execute({
        "title": "Research grant program",
        "objective": "Research public grant eligibility",
        "input": {"query": "small business grants"},
    }))
    assert result["execution"]["mode"] == "deep_research"
    assert result["execution"]["agents"] == [
        "read_only_browser_research", "text_synthesis"
    ]
    assert result["execution"]["source_urls"] == ["https://example.org/report"]
    assert "## Findings" in result["output"]
    assert "## Browser research record" in result["output"]
    assert result["execution"]["verification"] == "model_assisted_not_independently_verified"
