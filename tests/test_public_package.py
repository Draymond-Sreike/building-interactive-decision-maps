from __future__ import annotations

import importlib.util
import re
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "building-interactive-decision-maps"
FIXTURE = Path(__file__).parent / "fixtures" / "valid_map"
REFERENCES = {
    "decision-and-idea-contracts.md",
    "lifecycle-and-markdown-sync.md",
    "local-security-and-concurrency.md",
    "neutral-example.md",
    "project-architecture.md",
    "testing-and-browser-acceptance.md",
    "visual-design-contract.md",
}


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"Cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class PublicPackageTests(unittest.TestCase):
    def test_repository_files_and_skill_shape(self) -> None:
        for path in (ROOT / "README.md", ROOT / "README_EN.md", ROOT / "LICENSE"):
            self.assertTrue(path.is_file(), path)
        self.assertTrue((SKILL / "SKILL.md").is_file())
        self.assertTrue((SKILL / "agents" / "openai.yaml").is_file())
        self.assertEqual(REFERENCES, {p.name for p in (SKILL / "references").glob("*.md")})
        shell = SKILL / "assets" / "decision-map-shell"
        self.assertEqual({"index.html", "styles.css", "app.js"}, {p.name for p in shell.glob("*") if p.is_file()})

    def test_frontmatter_and_direct_reference_routing(self) -> None:
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?s)^---\s*\nname: building-interactive-decision-maps\n")
        self.assertIn("description: Use when", text)
        links = set(re.findall(r"\]\(references/([^\s)#]+\.md)(?:#[^)]+)?\)", text))
        self.assertEqual(REFERENCES, links)

    def test_readme_images_exist(self) -> None:
        expected = {
            "decision-map-desktop.png",
            "node-details-and-ideas.png",
            "mobile-layout.png",
        }
        image_root = ROOT / "docs" / "images"
        self.assertEqual(expected, {p.name for p in image_root.glob("*.png")})
        for name in expected:
            self.assertGreater((image_root / name).stat().st_size, 1_000)

    def test_public_tree_contains_no_private_absolute_paths(self) -> None:
        absolute_windows_user_path = re.compile(r"[A-Za-z]:[\\/](?:Users|Documents)[\\/]", re.IGNORECASE)
        text_suffixes = {".md", ".py", ".yaml", ".yml", ".json", ".txt", ".js", ".css", ".html"}
        forbidden_fragments = (
            ".super" + "powers",
            "chapter" + "4_decision_map",
            "codex-" + "clipboard",
        )
        for path in ROOT.rglob("*"):
            if (
                not path.is_file()
                or ".git" in path.parts
                or (path.suffix.lower() not in text_suffixes and path.name not in {"LICENSE", ".gitignore"})
            ):
                continue
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(absolute_windows_user_path.search(text), path)
            for fragment in forbidden_fragments:
                self.assertNotIn(fragment, text, path)

    def test_visual_shell_uses_the_unified_dark_card_contract(self) -> None:
        shell = SKILL / "assets" / "decision-map-shell"
        styles = (shell / "styles.css").read_text(encoding="utf-8")
        index = (shell / "index.html").read_text(encoding="utf-8")
        app = (shell / "app.js").read_text(encoding="utf-8")
        for fragment in ("--dm-canvas: #010102", "--dm-surface-1: #0f1011", "--dm-focus: #5e6ad2", "@media (max-width: 900px)"):
            self.assertIn(fragment, styles)
        self.assertIn("[hidden] { display: none !important; }", styles)
        for fragment in ('class="topbar"', 'class="toolbar"', 'class="workspace"', 'class="detail-panel"', 'class="legend"'):
            self.assertIn(fragment, index)
        self.assertIn("append('rect')", app)
        self.assertIn("node-body", app)

    def test_static_auditor_accepts_neutral_fixture_without_writing(self) -> None:
        auditor = load_module("public_audit_generated_map", SKILL / "scripts" / "audit_generated_map.py")
        before = {p.relative_to(FIXTURE): p.read_bytes() for p in FIXTURE.rglob("*") if p.is_file()}
        report = auditor.audit_project(FIXTURE, Path("config.json"))
        after = {p.relative_to(FIXTURE): p.read_bytes() for p in FIXTURE.rglob("*") if p.is_file()}
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(before, after)

    def test_loopback_probe_rejects_non_loopback_urls(self) -> None:
        probe = load_module("public_probe_loopback_service", SKILL / "scripts" / "probe_loopback_service.py")
        parsed = probe.validate_loopback_url("http://127.0.0.1:8123")
        self.assertEqual((parsed.host, parsed.port), ("127.0.0.1", 8123))
        for value in ("https://127.0.0.1:8123", "http://localhost:8123", "http://0.0.0.0:8123"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    probe.validate_loopback_url(value)


if __name__ == "__main__":
    unittest.main()
