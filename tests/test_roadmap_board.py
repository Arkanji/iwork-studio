"""The roadmap board script: what `plan` and `sync` would change."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("roadmap_project", ROOT / "scripts" / "roadmap_project.py")
rp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rp)


def test_diff_adds_changes_archives_and_leaves_the_rest():
    board = [{"id": "1", "title": "A", "values": {"Status": "Todo", "Sprints": 1}},
             {"id": "2", "title": "B", "values": {}},
             {"id": "3", "title": "Added by hand", "values": {}}]
    items = [{"title": "A", "status": "Done", "sprints": 1, "release": ""},
             {"title": "B", "archived": True},
             {"title": "C", "status": "Todo"},
             {"title": "Never on the board", "archived": True}]
    add, change, archive = rp.diff(items, board)
    assert [i["title"] for i in add] == ["C"]
    assert [(b["id"], name, old, new) for b, name, old, new in change] == [("1", "Status", "Todo", "Done")]
    assert [b["id"] for b in archive] == ["2"]


class FakeGitHub:
    def __init__(self, items):
        self.items, self.writes = items, []

    def q(self, query, **variables):
        if query.startswith("mutation"):
            self.writes.append(query)
            return {}
        if "projectsV2" in query:
            return {"viewer": {"id": "u", "login": "x", "projectsV2": {"nodes": [{"id": "p", "number": 1, "title": "T"}]}}}
        return {"node": {"id": "p", "url": "", "fields": {"nodes": []}, "items": {"nodes": self.items}}}


def test_plan_writes_nothing_and_does_not_name_board_only_items(capsys):
    gh = FakeGitHub([{"id": "1", "content": {"title": "Private idea"}, "fieldValues": {"nodes": []}}])
    rp.sync(gh, {"project": "T", "items": [{"title": "New"}]}, write=False)
    out = capsys.readouterr().out
    assert gh.writes == []
    assert "add: New" in out and "1 only on the board" in out and "Private idea" not in out


def test_roadmap_file_is_valid():
    items = json.loads((ROOT / "specs" / "roadmap.json").read_text(encoding="utf-8"))["items"]
    assert len({i["title"] for i in items}) == len(items)
    assert {i["track"] for i in items} <= {name for name, *_ in rp.TRACKS}
    assert {i["status"] for i in items} <= {"Todo", "In Progress", "Done"}
