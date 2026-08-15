# Building Interactive Decision Maps

[中文](README.md) · [MIT License](LICENSE)

A workflow Skill for Codex that turns confirmed decisions, open questions, and user ideas into a maintainable local interactive decision map with safe Markdown synchronization.

![Desktop decision map overview](docs/images/decision-map-desktop.png)

## What it solves

Long-running projects often mix confirmed decisions with suggestions, overwrite superseded conclusions, and lose notes that users leave beside individual decision nodes.

This Skill teaches Codex to build a project-local tool with three separate data responsibilities:

- **Formal decisions** are updated only after explicit user confirmation and remain read-only on the web page.
- **Node ideas** are plain-text notes that users can leave for a later Codex discussion.
- **Linked Markdown** is updated only inside stable markers rather than by rewriting entire documents.

This is not a fixed business dataset or a complete application that runs without project setup. The Skill includes one unified dark card-based visual shell; Codex first studies the target project, asks the user to approve the tracked nodes, and then creates a self-contained tool from that shell and the safety contracts.

## Screenshots

| Node details and idea inbox | Mobile layout |
| --- | --- |
| ![Node details and idea inbox](docs/images/node-details-and-ideas.png) | ![Mobile layout](docs/images/mobile-layout.png) |

## Highlights

- Visual states for `confirmed`, `open`, and `superseded` decisions.
- One default visual language: near-black canvas, layered charcoal panels, rectangular card nodes, and a restrained lavender focus accent.
- Filtering, collapse/expand, selection, zoom, pan, and reset-view controls.
- A plain-text idea inbox for every node, with unread, read, processed, and withdrawn evidence.
- Revision, SHA-256, compare-and-swap, and recoverable transaction safeguards.
- Formal decisions and Markdown change only through user-authorized local maintenance commands.
- A loopback-only `127.0.0.1` service with no CDN, database, cloud service, API key, or runtime Node build chain.
- A static generated-project auditor and a loopback service protocol probe.

## Installation

Requirements: Codex and Python 3.10 or newer. Node.js is optional for generated-project frontend state tests and is not a runtime dependency.

### Option 1: Ask Codex to install from GitHub

```text
Install the building-interactive-decision-maps Skill from https://github.com/Draymond-Sreike/building-interactive-decision-maps.
```

### Option 2: Manual installation

Windows PowerShell:

```powershell
git clone https://github.com/Draymond-Sreike/building-interactive-decision-maps.git
Copy-Item -Recurse -Force .\building-interactive-decision-maps\skills\building-interactive-decision-maps "$env:USERPROFILE\.codex\skills\"
```

macOS / Linux:

```bash
git clone https://github.com/Draymond-Sreike/building-interactive-decision-maps.git
cp -R building-interactive-decision-maps/skills/building-interactive-decision-maps ~/.codex/skills/
```

Start a new Codex task after installation so the Skill list refreshes.

## Usage

From the target project, ask Codex:

```text
Use $building-interactive-decision-maps to build a maintainable local interactive decision map for this project.
```

Codex will:

1. Read the target project's instructions, source documents, and current changes.
2. Clarify one key question at a time: topic, scope, linked Markdown, and state semantics.
3. Build a source-linked candidate ledger and ask the user to approve the initial tracked nodes.
4. Generate a local service, native web page, JSON ledgers, tests, and launchers inside the target project.
5. Run deterministic tests, service probes, and real-browser acceptance checks.
6. Read unread ideas only when the same map topic is being discussed later.
7. Synchronize formal decisions and Markdown only after explicit user confirmation.

## Generated responsibility boundaries

Names may adapt to the target project, but the generated tool keeps these responsibilities:

```text
target-project/
├── decision_maps/              # Project registry and per-map data
├── decision_map/               # Validation, maintenance, transactions, service
├── web/                        # Native HTML / CSS / JavaScript
├── assets/                     # Local D3 7.9.0 and its license
├── tests/                      # Python and frontend-state tests
├── docs/                       # Project Markdown with stable markers
└── open-<map-slug>.cmd         # Windows launcher
```

## Safety model

- Formal-decision HTTP endpoints are read-only; the web page cannot confirm or edit formal conclusions.
- Idea writes accept only configured nodes, plain text, allow-listed fields, same-origin requests, and the current instance token.
- The service rejects non-loopback hosts, path traversal, directory listing, unknown static files, and arbitrary project-file access.
- Stable markers, revisions, and hashes protect Markdown updates; drift or an unrecovered transaction stops publication instead of silently overwriting files.
- Generated tools remain self-contained inside their target projects and do not depend on this Skill's installation directory at runtime.

## Repository layout

```text
.
├── README.md
├── README_EN.md
├── LICENSE
├── docs/images/
├── skills/building-interactive-decision-maps/
│   ├── SKILL.md
│   ├── agents/openai.yaml
│   ├── assets/decision-map-shell/
│   ├── references/
│   └── scripts/
└── tests/
```

Repository-level READMEs are for people. The Skill directory contains only files required for Codex to execute the workflow.

## Validation

Run from the repository root:

```powershell
python -m unittest discover -s tests -v
```

Inspect the two tools independently:

```powershell
python skills/building-interactive-decision-maps/scripts/audit_generated_map.py --help
python skills/building-interactive-decision-maps/scripts/probe_loopback_service.py --help
```

A passing static audit does not replace real-browser acceptance. An HTTP 200 response alone does not prove interaction, recovery, or data consistency.

## Known limitations

- This repository ships a Codex workflow Skill, not a hosted SaaS product or universal business-node dataset.
- Initial tracked nodes require user approval; adding an open node does not confirm an answer.
- A Windows symlink security test may be skipped when the operating system cannot create test symlinks; that skip is not cross-machine proof.

## License

Released under the [MIT License](LICENSE). Generated projects retain the ISC license for their bundled D3 asset.
