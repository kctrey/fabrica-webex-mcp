"""Validate cross-platform plugin manifests, icons, skill layout, and bundled assets."""
import json
import re
import struct
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

AGENT_PLUGINS_1_0_MANIFEST_KEYS = {
    "$schema",
    "name",
    "version",
    "description",
    "author",
    "homepage",
    "repository",
    "license",
    "keywords",
    "extensions",
}
AGENT_PLUGINS_1_0_MCP_KEYS = {"$schema", "mcpServers"}
AGENT_PLUGINS_1_0_STDIO_KEYS = {"type", "command", "args", "env", "cwd", "extensions"}
ANTIGRAVITY_MANIFEST_KEYS = {
    "$schema",
    "name",
    "displayName",
    "description",
    "version",
    "disabled",
    "logo",
    "suggestedPrompts",
    "skills",
    "author",
    "homepage",
    "repository",
    "license",
    "keywords",
    "extensions",
}
KEBAB_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def _read_json(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def _pyproject_version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def test_agent_plugins_1_0_manifest_and_mcp():
    manifest = _read_json("plugin.json")
    assert set(manifest) <= AGENT_PLUGINS_1_0_MANIFEST_KEYS
    assert manifest["$schema"] == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    assert KEBAB_RE.match(manifest["name"])
    assert manifest["version"] == _pyproject_version()
    assert "displayName" not in manifest  # Agent Plugins 1.0.0 closed schema excludes displayName

    mcp = _read_json("mcp.json")
    assert set(mcp) == AGENT_PLUGINS_1_0_MCP_KEYS
    assert mcp["$schema"] == "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
    srv = mcp["mcpServers"]["fabrica-webex"]
    assert set(srv) <= AGENT_PLUGINS_1_0_STDIO_KEYS
    assert srv == {"type": "stdio", "command": "fabrica-webex-mcp", "args": ["serve"]}


def test_antigravity_manifest_and_mcp():
    manifest = _read_json(".antigravity-plugin/plugin.json")
    assert set(manifest) <= ANTIGRAVITY_MANIFEST_KEYS
    assert manifest["$schema"] == "https://antigravity.google/schemas/v1/plugin.json"
    assert KEBAB_RE.match(manifest["name"])
    assert manifest["version"] == _pyproject_version()
    assert not manifest["displayName"].endswith(("Plugin", "MCP"))
    assert 1 <= len(manifest["suggestedPrompts"]) <= 3
    assert all(isinstance(p, str) and p.strip() for p in manifest["suggestedPrompts"])
    assert (ROOT / manifest["logo"]).is_file()

    mcp = _read_json("mcp_config.json")
    assert mcp["mcpServers"]["fabrica-webex"] == {"command": "fabrica-webex-mcp", "args": ["serve"]}


def test_claude_plugin_and_marketplace():
    manifest = _read_json(".claude-plugin/plugin.json")
    assert KEBAB_RE.match(manifest["name"])
    assert manifest["version"] == _pyproject_version()
    assert manifest["author"]["name"]
    # Default folders/files (skills/, .mcp.json) should not be redundantly overridden
    assert "skills" not in manifest
    assert "mcpServers" not in manifest

    mkt = _read_json(".claude-plugin/marketplace.json")
    assert KEBAB_RE.match(mkt["name"])
    assert mkt["owner"]["name"]
    entries = mkt["plugins"]
    assert len(entries) == 1
    entry = entries[0]
    assert entry["name"] == manifest["name"]
    assert entry["source"] == "./"
    assert "version" not in entry  # plugin.json is authoritative for relative-path sources

    mcp = _read_json(".mcp.json")
    assert mcp["mcpServers"]["fabrica-webex"] == {"command": "fabrica-webex-mcp", "args": ["serve"]}


def test_gemini_extension_manifest():
    ext = _read_json("gemini-extension.json")
    assert KEBAB_RE.match(ext["name"])
    assert ext["version"] == _pyproject_version()
    assert ext["description"]
    servers = ext["mcpServers"]
    assert all("_" not in key for key in servers)  # Gemini CLI policy parser warns on underscores
    assert servers["fabrica-webex"] == {"command": "fabrica-webex-mcp", "args": ["serve"]}


def test_plugin_icons_valid():
    svg_text = (ROOT / "assets/icon.svg").read_text(encoding="utf-8")
    root = ET.fromstring(svg_text)
    assert root.tag.endswith("svg")
    assert "<script" not in svg_text.lower()
    without_ns = svg_text.replace('xmlns="http://www.w3.org/2000/svg"', "")
    assert "http://" not in without_ns.lower()
    assert "https://" not in without_ns.lower()

    png = (ROOT / "assets/icon.png").read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    width, height, bit_depth, color_type = struct.unpack(">IIBB", png[16:26])
    assert (width, height) == (512, 512)
    assert bit_depth == 8
    assert color_type == 6  # RGBA with alpha transparency


def test_skill_layout_frontmatter_and_references():
    assert not (ROOT / "skill").exists(), "Legacy singular skill/ directory should not remain"
    skill_dir = ROOT / "skills/webex-org"
    skill_md = skill_dir / "SKILL.md"
    assert skill_md.is_file()
    text = skill_md.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    fm = text.split("---\n", 2)[1]
    assert "name: webex-org" in fm
    desc_lines = [line.strip() for line in fm.splitlines() if not line.startswith("name:") and line.strip()]
    desc_text = " ".join(desc_lines).removeprefix("description:").lstrip(">- ").strip()
    assert 20 <= len(desc_text) <= 1024

    # All relative reference links in SKILL.md must exist
    refs = set(re.findall(r"\((references/[^)]+\.md)\)", text))
    assert refs == {
        "references/setup.md",
        "references/devices.md",
        "references/scim.md",
        "references/audio-announcements.md",
        "references/license-report-fallback.md",
    }
    for ref in refs:
        assert (skill_dir / ref).is_file()

    # No personal org or test-user identifiers should remain in published skill docs
    all_skill_text = "\n".join(p.read_text(encoding="utf-8") for p in skill_dir.rglob("*.md"))
    for forbidden in ("KC Amalgamated", "kc_amalgamated", "omfs", "Jimmy Carr", "demo orgs"):
        assert forbidden not in all_skill_text


def test_scopes_example_template_in_sync():
    root_tpl = (ROOT / "scopes.example.txt").read_text(encoding="utf-8")
    pkg_tpl = (ROOT / "src/fabrica_webex_mcp/scopes.example.txt").read_text(encoding="utf-8")
    assert root_tpl == pkg_tpl
