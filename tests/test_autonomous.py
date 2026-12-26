"""Tests for the TEKRON NEXUS autonomous tool-using agent."""
import asyncio
import hashlib

from app.agents.autonomous import AutonomousAgent


class FakeResearch:
    async def execute(self, task):
        return {"output": "Source: https://example.org\nVerified public information.", "execution": {}}


def test_autonomous_executes_tools_and_verifies_artifact(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_AGENT_WORKSPACE", str(tmp_path))
    agent = AutonomousAgent(research_agent=FakeResearch())
    result = asyncio.run(agent.execute({
        "id": "t1",
        "title": "Analyze and document",
        "objective": "Research official deadline and compute a summary, then write a report.",
        "input": {"context": "RoofBot NSF SBIR pitch", "constraints": ["No external actions"]},
    }))
    assert "TEKRON NEXUS" in result["output"]
    tools = [s["tool"] for s in result["execution"]["steps"]]
    assert "web_search" in tools
    assert "run_python" in tools
    assert "write_file" in tools
    assert "verify" in tools
    assert result["execution"]["verification"]["verified"] is True
    assert (tmp_path / "deliverable.md").is_file()
    assert result["execution"]["external_actions"] is False


def test_autonomous_gates_external_actions(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_AGENT_WORKSPACE", str(tmp_path))
    agent = AutonomousAgent()
    result = asyncio.run(agent.execute({
        "id": "t2",
        "title": "Outreach",
        "objective": "Send emails to roofing companies about donating to RoofBot.",
        "input": {},
    }))
    assert result["execution"]["requires_approval"] is True
    assert result["execution"]["steps"] == []
    assert not (tmp_path / "deliverable.md").exists()


def test_workspace_path_traversal_blocked(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_AGENT_WORKSPACE", str(tmp_path))
    agent = AutonomousAgent()
    try:
        agent.tool_write_file("../escape.txt", "bad")
    except ValueError:
        pass
    else:
        raise AssertionError("Path traversal was not blocked")
    assert not (tmp_path.parent / "escape.txt").exists()


def test_python_sandbox_returns_output(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_AGENT_WORKSPACE", str(tmp_path))
    agent = AutonomousAgent()
    out = agent.tool_run_python("print(6 * 7)")
    assert out["returncode"] == 0
    assert "42" in out["stdout"]
