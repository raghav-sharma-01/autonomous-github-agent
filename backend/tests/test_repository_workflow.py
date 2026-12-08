from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, interrupt

import app.agents.repository_workflow as workflow
from app.agents.repository_workflow import (
    PatchProposal,
    ProposedFile,
    _apply_proposal,
    _context_files,
    _safe_relative_path,
    _test_commands,
)


def proposal(path: str, operation: str = "modify", content: str = "changed\n") -> PatchProposal:
    return PatchProposal(root_cause="A bug", summary="Fix it", affected_files=[path],
                         changes=[ProposedFile(path=path, operation=operation, content=content, reason="Fix regression")])


def test_safe_relative_path_accepts_repository_source():
    assert _safe_relative_path("src/agent.py").as_posix() == "src/agent.py"


@pytest.mark.parametrize("path", ["../outside.py", "/tmp/outside.py", ".env", "secrets/key.pem", "id_rsa", "image.png"])
def test_safe_relative_path_rejects_unsafe_or_sensitive_paths(path: str):
    with pytest.raises(RuntimeError):
        _safe_relative_path(path)


def test_apply_proposal_produces_reviewable_diff(tmp_path: Path):
    target = tmp_path / "src" / "agent.py"
    target.parent.mkdir()
    target.write_text("old\n", encoding="utf-8")

    files, diff = _apply_proposal(tmp_path, proposal("src/agent.py"), {"src/agent.py"})

    assert files[0]["path"] == "src/agent.py"
    assert files[0]["content"] == "changed\n"
    assert "-old" in diff and "+changed" in diff
    assert target.read_text(encoding="utf-8") == "changed\n"


def test_apply_proposal_rejects_edits_to_uninspected_files(tmp_path: Path):
    target = tmp_path / "src" / "other.py"
    target.parent.mkdir()
    target.write_text("untouched\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="not included in the inspected source context"):
        _apply_proposal(tmp_path, proposal("src/other.py"), {"src/agent.py"})
    assert target.read_text(encoding="utf-8") == "untouched\n"


def test_context_files_never_includes_secret_files(tmp_path: Path):
    (tmp_path / "agent.py").write_text("def run(): pass\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=private\n", encoding="utf-8")
    (tmp_path / "private.pem").write_text("private key\n", encoding="utf-8")

    context = _context_files(tmp_path, {"title": "agent bug", "body": "run function"})

    assert [item["path"] for item in context] == ["agent.py"]
    assert "private" not in repr(context)


def test_test_command_detection_is_explicit(tmp_path: Path):
    (tmp_path / "tests").mkdir()
    assert _test_commands(tmp_path) == (["python", "-m", "pytest", "-q"], "python")
    (tmp_path / "tests").rmdir()
    assert _test_commands(tmp_path) is None


@pytest.mark.parametrize("decision,opens_pr", [("approve", True), ("reject", False)])
def test_delivery_graph_saves_and_resumes_change_review(monkeypatch, decision: str, opens_pr: bool):
    opened = []
    monkeypatch.setattr(workflow, "_repository_explorer_node", lambda state: {"issue": {}, "context": []})
    monkeypatch.setattr(workflow, "_code_fixer_node", lambda state: {"patch_ready": True})
    monkeypatch.setattr(workflow, "_testing_agent_node", lambda state: {"ready_for_review": True})
    monkeypatch.setattr(workflow, "_change_review_node", lambda state: {"decision": interrupt({"type": "code_change_approval"})})
    monkeypatch.setattr(workflow, "_record_change_decision", lambda state: {"approved": state["decision"]["decision"] == "approve"})
    monkeypatch.setattr(workflow, "_create_pr_node", lambda state: opened.append(state["execution_id"]) or {"pr_creation_finished": True})
    graph = workflow._delivery_graph(InMemorySaver())
    config = {"configurable": {"thread_id": f"test-{decision}"}}

    graph.invoke({"execution_id": "execution"}, config)
    graph.invoke(Command(resume={"decision": decision}), config)

    assert bool(opened) is opens_pr
    if opens_pr:
        assert opened == ["execution"]
