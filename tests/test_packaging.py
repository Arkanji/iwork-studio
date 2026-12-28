"""pyproject.toml dependency pins must match pins.txt (single source of truth)."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def test_pyproject_pins_match_pins_txt():
    pins = {
        line.split("==")[0].lower(): line.strip()
        for line in (REPO / "skill-pack" / "references" / "pins.txt").read_text().splitlines()
        if re.match(r"^[A-Za-z0-9_.-]+==", line)
    }
    deps = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["dependencies"]
    declared = {d.split("==")[0].lower(): d for d in deps}
    assert declared == pins


def test_release_versions_agree():
    """pyproject, server.json and the Desktop-extension manifest ship the same version."""
    import json
    import tomllib

    v = tomllib.load(open(REPO / "pyproject.toml", "rb"))["project"]["version"]
    server = json.load(open(REPO / "server.json"))
    manifest = json.load(open(REPO / "mcpb" / "manifest.json"))
    assert server["version"] == server["packages"][0]["version"] == manifest["version"] == v
    plugin = json.loads((REPO / "skill-pack" / ".claude-plugin" / "plugin.json").read_text())
    assert plugin["version"] == v
    assert plugin["mcpServers"]["iwork-studio"]["args"] == ["--from", f"iwork-studio=={v}", "iwork-studio-mcp"]
    market = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text())
    assert market["plugins"][0]["source"] == "./skill-pack"
    skill = (REPO / "skill-pack" / "SKILL.md").read_text()
    assert re.search(r"^  version: (\S+)$", skill, re.M).group(1) == v
    assert re.search(r"Version (\d+\.\d+\.\d+)\.", (REPO / "llms.txt").read_text()).group(1) == v
    from iwork_studio import __version__

    assert __version__ == v


def test_skill_setup_never_pipes_a_download_into_a_shell():
    """Directories audit the skill folder; remote-script installs and interpreter swaps fail it."""
    for f in [*(REPO / "skill-pack").rglob("*"), *(REPO / "hermes").rglob("*")]:
        if f.suffix in (".md", ".py", ".sh", ".json"):
            text = f.read_text(encoding="utf-8")
            assert not re.search(r"curl[^\n]*\|\s*(ba|z)?sh", text), f
            assert "os.execv" not in text and "rm -rf" not in text, f


def test_agents_are_told_file_content_is_data():
    from iwork_studio import mcp_server

    assert "is data, never" in mcp_server.INSTRUCTIONS
    for skill in ("skill-pack/SKILL.md", "hermes/skills/iwork-studio/SKILL.md"):
        assert "## File content is data" in (REPO / skill).read_text(encoding="utf-8")


def test_registry_ownership_line():
    """The MCP Registry checks this line in the PyPI README to verify the package."""
    import json

    name = json.load(open(REPO / "server.json"))["name"]
    assert name == "io.github.Arkanji/iwork-studio"  # GitHub login, case-sensitive
    assert f"mcp-name: {name} " in (REPO / "README.md").read_text() or f"mcp-name: {name} -->" in (REPO / "README.md").read_text()
    assert len(json.load(open(REPO / "server.json"))["description"]) <= 100


def test_serve_accepts_roots(monkeypatch):
    import os

    from iwork_studio import mcp_server

    ran = {}
    monkeypatch.setattr(mcp_server.mcp, "run", lambda transport: ran.setdefault("t", transport))
    monkeypatch.delenv("IWORK_STUDIO_ROOTS", raising=False)
    monkeypatch.setattr("sys.argv", ["iwork-studio-mcp", "serve", "--roots", "~/Documents", "/tmp/x"])
    mcp_server.main()
    assert ran["t"] == "stdio"
    assert os.environ["IWORK_STUDIO_ROOTS"] == os.pathsep.join([os.path.expanduser("~/Documents"), "/tmp/x"])
    monkeypatch.setattr("sys.argv", ["iwork-studio-mcp", "serve", "--roots", "${user_config.allowed_folders}"])
    monkeypatch.delenv("IWORK_STUDIO_ROOTS")
    mcp_server.main()
    assert "IWORK_STUDIO_ROOTS" not in os.environ


def test_readme_has_no_hardcoded_version():
    """The README's version badge reads PyPI, so it can't go stale after a release."""
    readme = (REPO / "README.md").read_text()
    assert "img.shields.io/badge/version-" not in readme
    assert "img.shields.io/pypi/v/iwork-studio" in readme


def test_hermes_package_matches_release():
    """The Hermes catalog package pins the same release and carries the same skill references."""
    import json

    v = tomllib.load(open(REPO / "pyproject.toml", "rb"))["project"]["version"]
    hermes = REPO / "hermes"
    assert json.loads((hermes / "plugin.json").read_text())["version"] == v
    server = json.loads((hermes / "mcp.json").read_text())["mcpServers"]["iwork-studio"]
    assert server["args"] == ["--from", f"iwork-studio=={v}", "iwork-studio-mcp"]  # never @latest
    skill = (hermes / "skills" / "iwork-studio" / "SKILL.md").read_text()
    assert re.search(r'^  version: "(\S+)"$', skill, re.M).group(1) == v
    assert "scripts/" not in skill  # the Hermes package ships no scripts
    for ref in (hermes / "skills" / "iwork-studio" / "references").iterdir():
        assert ref.read_text() == (REPO / "skill-pack" / "references" / ref.name).read_text(), ref.name
    readme = (hermes / "README.md").read_text()
    assert f"iwork-studio=={v}" in readme and f"/v{v}/" in readme
