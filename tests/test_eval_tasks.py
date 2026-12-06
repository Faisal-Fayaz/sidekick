"""The live eval task set is checked offline (#283).

The harness itself (`docs/probe-evals.py`) spends model time and money, so it
is not part of `pytest`. But the task set it reads is: a task set that rots —
a prompt that no longer applies, an expectation that can never be met — makes
the live numbers meaningless, and nobody notices until the leaderboard is
wrong.

These tests keep the set honest without running a model.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TASKS_PATH = ROOT / "docs" / "eval" / "tasks.json"
HARNESS_PATH = ROOT / "docs" / "probe-evals.py"

KINDS = {"chat", "tool", "network"}


def _harness():
    """Import the harness script by path (it lives in docs/, not the package)."""
    spec = importlib.util.spec_from_file_location("probe_evals", HARNESS_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tasks() -> list[dict]:
    return json.loads(TASKS_PATH.read_text())["tasks"]


def test_task_set_is_valid():
    raw = json.loads(TASKS_PATH.read_text())
    assert raw["schema"] == 1
    tasks = raw["tasks"]
    assert tasks, "the task set is empty"
    ids = [t["id"] for t in tasks]
    assert len(ids) == len(set(ids)), "duplicate task ids"
    for task in tasks:
        assert task["id"].strip(), "a task has no id"
        assert task["prompt"].strip(), f"{task['id']} has no prompt"
        assert task["kind"] in KINDS, f"{task['id']} has an unknown kind {task['kind']!r}"
        assert task["why"].strip(), f"{task['id']} does not say what it probes"
        has_expect = bool(task.get("expect"))
        has_from = bool(task.get("expect_from"))
        assert has_expect or has_from, f"{task['id']} expects nothing"


def test_task_set_covers_the_seeds():
    """The seeds the issue names: a greeting, a short answer, a grounding
    one-liner, a tool turn, and a network task."""
    kinds = {t["kind"] for t in _tasks()}
    assert kinds == KINDS, f"the task set lost a kind: {kinds}"
    ids = " ".join(t["id"] for t in _tasks())
    for seed in ("p1_greeting", "p2_", "p3_grounding", "p4_tool_turn", "p5_network"):
        assert seed in ids, f"the seed task {seed} is gone"


def test_the_network_task_is_isolated():
    """A task that fetches must be marked, so it is never run by accident."""
    network = [t for t in _tasks() if t["kind"] == "network"]
    assert network, "there is no network task to isolate"
    for task in network:
        assert task["id"].startswith("p5_"), task["id"]


def test_tool_tasks_name_the_tool_they_need():
    """A tool task that does not say which tool it needs cannot be judged."""
    for task in _tasks():
        if task["kind"] == "tool":
            assert task.get("tool"), f"{task['id']} is a tool task with no tool"


def test_verdict_rules():
    """OBEYED / PARAPHRASED / FAILED, the probe-routing verdict style."""
    module = _harness()
    verdict = module.verdict
    assert verdict("the answer is banana", ["banana"]) == "OBEYED"
    assert verdict("BANANA!", ["banana"]) == "OBEYED"
    assert verdict("banana split", ["banana", "yellow"]) == "PARAPHRASED"
    assert verdict("something else", ["banana"]) == "FAILED"
    # A task that needed a tool and never called it is FAILED, whatever it said.
    assert verdict("banana", ["banana"], tool_ran=False) == "FAILED"
    assert verdict("", [], tool_ran=True) == "OBEYED"


def test_pass_at_k_estimator():
    """The unbiased estimator: 1 - C(n-c, k) / C(n, k)."""
    module = _harness()
    pak = module.pass_at_k
    assert pak(4, 0, 1) == 0.0
    assert pak(4, 4, 1) == 1.0
    assert pak(4, 2, 1) == 0.5
    assert abs(pak(10, 5, 1) - 0.5) < 1e-9
    # k = n asks "was it ever solved": one solve in four is a pass.
    assert pak(4, 1, 4) == 1.0
    assert pak(4, 0, 4) == 0.0
    # More samples cannot make a never-solved task pass.
    assert pak(8, 0, 4) == 0.0


def test_harness_loads_the_committed_task_set():
    module = _harness()
    tasks = module.load_tasks()
    assert [t["id"] for t in tasks] == [t["id"] for t in _tasks()]


def test_targets_parse_provider_model_and_price():
    module = _harness()
    target = module.parse_target("openrouter:openai/gpt-4o-mini@0.15")
    assert target["provider"] == "openrouter"
    assert target["model"] == "openai/gpt-4o-mini"
    assert target["price"] == 0.15
    # A model name can carry a colon of its own: `qwen3:4b` is one model.
    local = module.parse_target("ollama:qwen3:4b")
    assert local["provider"] == "ollama"
    assert local["model"] == "qwen3:4b"
    assert local["price"] == 0.0


def test_the_comparison_table_has_the_cost_column():
    """Local costs no API bill; a metered target costs what its tokens cost."""
    module = _harness()
    runs = [
        {
            "label": "ollama/qwen3:4b",
            "price": 0.0,
            "results": [
                {
                    "id": "p1_greeting",
                    "verdict": "OBEYED",
                    "seconds": 1.0,
                    "tokens": 100,
                    "total_tokens": 100,
                    "pass_at_1": 1.0,
                    "tools": [],
                }
            ],
        },
        {
            "label": "openrouter/gpt-4o-mini",
            "price": 0.15,
            "results": [
                {
                    "id": "p1_greeting",
                    "verdict": "OBEYED",
                    "seconds": 2.0,
                    "tokens": 100,
                    "total_tokens": 100,
                    "pass_at_1": 1.0,
                    "tools": [],
                }
            ],
        },
    ]
    out = module.render_comparison(runs)
    assert "no API bill" in out
    assert "$0.0000" in out
    assert "pass@1" in out


def test_render_emits_the_three_tables():
    module = _harness()
    results = [
        {
            "id": "p1_greeting",
            "kind": "chat",
            "verdict": "OBEYED",
            "seconds": 0.5,
            "ttft": 0.1,
            "tokens": 12,
            "tools": [],
            "answer": "hi",
        }
    ]
    out = module.render(results, price_per_mtok=0.5)
    assert "Speed" in out and "Quality" in out and "Cost" in out
    assert "1 obeyed" in out


def test_the_task_set_is_not_in_pytest_collection():
    """The harness spends model time; it must not be collected as a test."""
    assert not HARNESS_PATH.name.startswith("test_")
    assert HARNESS_PATH.parent.name == "docs"
    pyproject = (ROOT / "pyproject.toml").read_text()
    assert 'testpaths = ["tests"]' in pyproject


@pytest.mark.parametrize("path", [TASKS_PATH, HARNESS_PATH, ROOT / "docs" / "eval" / "README.md"])
def test_the_eval_files_exist(path):
    assert path.is_file(), f"{path} is missing"


def test_the_task_set_is_substantial_and_categorised():
    """A five-prompt set cannot distinguish an agent from a lucky guess (#534)."""
    tasks = _tasks()
    assert len(tasks) >= 60, f"only {len(tasks)} tasks in the benchmark"
    categories = {t.get("category") for t in tasks}
    assert {"chat", "grounding", "tool", "code", "reasoning", "network"} <= categories
    for task in tasks:
        assert task.get("category"), f"{task['id']} has no category"
        assert task.get("difficulty") in ("easy", "medium", "hard"), task["id"]


def test_scoring_is_weighted_and_explained():
    module = _harness()
    results = [
        {"id": "p1_greeting", "pass_at_1": 1.0},
        {"id": "c_code_01", "pass_at_1": 0.5},
        {"id": "c_reason_01", "pass_at_1": 0.0},
    ]
    data = module.score(results, _tasks())
    assert data["tasks"] == 3
    assert data["per_category"]["chat"] == 1.0
    assert data["per_category"]["code"] == 0.5
    assert 0 < data["capability_score"] < 100
    text = module.render_score(data)
    assert "capability score" in text and "head-to-head baselines" in text


def test_list_flag_shows_every_task():
    result = _harness().main(["--list"])
    assert result == 0


def test_cli_provider_is_not_ignored(monkeypatch, capsys):
    """A dead --provider made a 401 look like a capability failure (#534)."""
    module = _harness()
    seen = {}

    def fake_run_target(target, tasks, args):
        seen["provider"] = target["provider"]
        seen["model"] = target["model"]
        return []

    monkeypatch.setattr(module, "run_target", fake_run_target)
    assert module.main(["--provider", "ollama", "--model", "qwen3:4b"]) == 0
    assert seen["provider"] == "ollama"
    assert seen["model"] == "qwen3:4b"
    capsys.readouterr()


def test_real_tool_result_reaches_the_eval_verdict(tmp_path, monkeypatch, scripted_tool_turn):
    from sk.config import Config

    module = _harness()
    monkeypatch.chdir(tmp_path)
    note = tmp_path / "note.txt"
    note.write_text("Error: the blocked item was a pear")
    task = dict(
        id="fixture", kind="tool", tool="read_file", prompt="Read the note.", expect=["pear"]
    )
    for exists in (True, False):
        if not exists:
            note.unlink()
        scripted_tool_turn("read_file", {"path": str(note)}, "pear")
        result = module.run_task(task, Config(), allow_network=False)
        assert result["tools"] == ["read_file"]
        assert result["verdict"] == ("OBEYED" if exists else "FAILED")


def test_failed_command_cannot_satisfy_a_tool_task(tmp_path, monkeypatch, scripted_tool_turn):
    from sk.config import Config

    module = _harness()
    monkeypatch.chdir(tmp_path)
    scripted_tool_turn("exec", {"cmd": "ls missing-file"}, "pear")
    task = dict(id="fixture", kind="tool", tool="exec", prompt="Look up the item.", expect=["pear"])
    result = module.run_task(task, Config(), allow_network=False)
    assert result["tools"] == ["exec"]
    assert result["verdict"] == "FAILED"


def test_grounding_requires_the_derived_value(monkeypatch, scripted_tool_turn):
    from sk.config import Config

    module = _harness()
    task = next(t for t in module.load_tasks() if t["id"] == "p3_grounding")
    for output, verdict in [("CPU: Fixture CPU", "OBEYED"), ("unknown device", "FAILED")]:
        monkeypatch.setattr("sk.agent.dispatch_tool", lambda *a: output)
        scripted_tool_turn("sysinfo", {}, "Fixture CPU")
        assert module.run_task(task, Config(), allow_network=False)["verdict"] == verdict
