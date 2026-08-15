# Building Interactive Decision Maps

[English](README_EN.md) · [MIT License](LICENSE)

一个面向 Codex 的流程型 Skill：把项目中散落的已确认决定、待讨论问题和用户想法整理成可持续维护的本地交互决策图，并与 Markdown 文档安全同步。

![桌面端决策图总览](docs/images/decision-map-desktop.png)

## 它解决什么问题

复杂项目在持续讨论中很容易出现三类混乱：已确认内容与建议混在一起、旧结论被覆盖后失去历史、用户写在节点旁的想法无法被下一次 AI 对话准确发现。

这个 Skill 指导 Codex 为目标项目搭建一个独立的小工具，将三类信息分开管理：

- **正式决定**：只有用户明确确认后才能更新；网页只读。
- **节点想法**：用户可在网页中写入纯文本，留待后续 Codex 读取和讨论。
- **关联 Markdown**：只同步带稳定标记的区块，不重写整份文档。

它不是一套固定业务内容，也不是无需配置即可运行的完整应用。Skill 内置统一的深色卡片式视觉骨架；Codex 会先理解你的项目、让你确认要跟踪的节点，再用该骨架和安全合同生成自包含工具。

## 效果展示

| 节点详情与想法收件箱 | 手机窄屏布局 |
| --- | --- |
| ![节点详情与想法收件箱](docs/images/node-details-and-ideas.png) | ![手机窄屏布局](docs/images/mobile-layout.png) |

## 核心能力

- 用 `已确认 / 待讨论 / 已替代` 三组视觉语义展示决策状态。
- 默认且唯一采用近黑画布、深色分层面板、矩形卡片节点和紫蓝焦点的统一工作台风格。
- 支持节点筛选、展开/收起、选择、缩放、平移和恢复视图。
- 为每个节点提供纯文本想法收件箱，区分待读、已读、已处理和撤回。
- 通过 revision、SHA-256、CAS 和可恢复事务避免并发覆盖与文档漂移。
- 正式决定和 Markdown 只通过用户授权后的本地维护命令更新。
- 服务仅绑定 `127.0.0.1`，不依赖 CDN、数据库、云服务、API Key 或运行时 Node 构建链。
- 提供静态审计器和 loopback 服务探针，分别核查生成项目合同与运行服务安全语义。

## 安装

要求：Codex，以及 Python 3.10 或更高版本。Node.js 只用于生成项目的可选前端状态测试，不是运行时依赖。

### 方式一：让 Codex 从 GitHub 安装

在 Codex 中说：

```text
请从 https://github.com/Draymond-Sreike/building-interactive-decision-maps 安装 building-interactive-decision-maps Skill。
```

### 方式二：手动安装

Windows PowerShell：

```powershell
git clone https://github.com/Draymond-Sreike/building-interactive-decision-maps.git
Copy-Item -Recurse -Force .\building-interactive-decision-maps\skills\building-interactive-decision-maps "$env:USERPROFILE\.codex\skills\"
```

macOS / Linux：

```bash
git clone https://github.com/Draymond-Sreike/building-interactive-decision-maps.git
cp -R building-interactive-decision-maps/skills/building-interactive-decision-maps ~/.codex/skills/
```

安装后重新开始一个 Codex 任务，使 Skill 列表刷新。

## 使用

在目标项目中向 Codex 提出类似请求：

```text
使用 $building-interactive-decision-maps 为当前项目搭建一张可持续维护的本地交互决策图。
```

也可以直接说：

```text
把这个项目的需求分叉做成一张决策图；确定的节点打勾，待讨论节点标问号，并允许我在每个节点写想法。
```

Codex 会按以下顺序工作：

1. 读取目标项目指令、说明文档和当前改动。
2. 一次澄清一个关键问题，确定主题、范围、关联 Markdown 与状态语义。
3. 从来源文档形成候选节点台账，并让用户批准初始跟踪项。
4. 在目标项目内生成本地服务、原生网页、JSON 台账、测试和启动入口。
5. 运行确定性测试、服务探测和真实浏览器验收。
6. 后续只在讨论相同主题时读取待读想法。
7. 用户明确确认后，同步正式决定与 Markdown；网页本身不能替代确认。

## 生成结果的职责边界

文件名可随项目调整，但生成项目会保持这些职责：

```text
目标项目/
├── decision_maps/              # 项目注册表和每张图的独立数据
├── decision_map/               # 校验、维护命令、事务和本地服务
├── web/                        # 原生 HTML / CSS / JavaScript 页面
├── assets/                     # 本地 D3 7.9.0 与许可证
├── tests/                      # Python 与前端状态测试
├── docs/                       # 被稳定标记同步的项目 Markdown
└── open-<map-slug>.cmd         # Windows 双击入口
```

## 安全边界

- 正式决定的 HTTP 接口只读；网页没有“确认决定”或“编辑正式结论”的控件。
- 想法写入只接受允许节点、纯文本、明确字段、同源请求和当前实例令牌。
- 服务拒绝非 loopback 主机、路径穿越、目录列表、未知静态文件和任意项目文件读取。
- Markdown 更新受稳定标记、revision 与哈希保护；检测到漂移或未恢复事务时停止，不静默覆盖。
- 生成工具完全留在目标项目内，运行时不依赖本 Skill 的安装目录。

## 仓库结构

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

仓库级 README 用于人类阅读；Skill 文件夹内部只保留 Codex 执行工作流所需的文件。

## 验证

在仓库根目录运行：

```powershell
python -m unittest discover -s tests -v
```

两个工具也可以独立运行：

```powershell
python skills/building-interactive-decision-maps/scripts/audit_generated_map.py --help
python skills/building-interactive-decision-maps/scripts/probe_loopback_service.py --help
```

静态审计通过不等于真实浏览器验收通过；服务返回 HTTP 200 也不能单独证明交互、恢复和数据一致性全部正常。

## 已知限制

- 本仓库提供的是 Codex 工作流 Skill，不是托管 SaaS，也不直接提供一套适用于所有项目的业务节点。
- 初次搭建需要用户确认要跟踪的节点；待讨论节点不会因为进入图中而自动变成正式决定。
- Windows 符号链接安全测试可能因系统权限不可用而跳过，不能因此宣称该能力已在所有 Windows 环境验证。

## 许可证

本项目采用 [MIT License](LICENSE)。第三方 D3 资产在生成项目中继续保留其 ISC 许可证。
