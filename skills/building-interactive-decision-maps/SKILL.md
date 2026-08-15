---
name: building-interactive-decision-maps
description: Use when a project needs a local interactive decision map, a node-linked idea inbox, continued maintenance across sessions, or an audit of an existing map.
---

# 搭建交互决策图

## 核心原则

把正式决定、节点想法和关联 Markdown 当作不同职责的数据层，用可验证、可恢复的本地流程维持一致性。正式决定只来自用户明确确认；网页不能替代确认门。

## 先判断任务阶段

| 阶段 | 可观察条件 | 本次目标 |
| --- | --- | --- |
| 首次搭建 | 项目尚无可用登记项，或用户要求新建一张图 | 澄清范围、批准候选节点、搭建独立工具 |
| 后续维护 | 登记项唯一匹配当前讨论主题 | 读取匹配想法，讨论并安全同步明确决定 |
| 审计与修复 | 工具已存在但合同、数据、启动或页面表现需要核查 | 先复现和定位，再最小修复，保留有效数据 |

在任何阶段，先读取对目标路径生效的项目指令、项目说明、关联 Markdown 和现有改动。一次只问一个澄清问题，直到目标、图数量、主题边界、关联文档、状态语义和验收要求足够明确；不要用推测填补用户尚未决定的内容。

## 首次搭建

1. 明确项目根、每张图的 `map_slug`、主题、标题、关联 Markdown 及文档角色；多图必须逐图区分。
2. 读取 [项目架构](references/project-architecture.md)，按其中固定本地技术栈和等价职责边界设计独立工具；不得复制、读取或运行时依赖任何无关仓库。
3. 读取 [统一视觉设计合同](references/visual-design-contract.md)，从 `assets/decision-map-shell/` 复制唯一通用深色页面骨架，只替换项目标题、文本和数据适配，不自行改成其他风格。
4. 读取 [决策与想法合同](references/decision-and-idea-contracts.md)，从来源文档形成带来源的候选台账，区分 `confirmed`、`open`、`superseded` 和无法判断项。
5. 请用户逐项批准全部初始跟踪节点。批准 `open` 节点只表示“跟踪这个问题”，不表示确认其答案；未经明确批准的候选不得进入正式台账。
6. 读取 [生命周期与 Markdown 同步](references/lifecycle-and-markdown-sync.md)，实现两阶段流程、稳定标记、项目注册表和最近作用域的维护区块。
7. 读取 [本地安全与并发](references/local-security-and-concurrency.md)，实现 loopback 服务、正式决策 HTTP 只读、想法窄写、CAS、安全替换和可恢复事务。
8. 搭建 Python 3.10+、原生 HTML/CSS/JavaScript、本地 D3 7.9.0、JSON 双台账、Markdown 同步、Windows 启动入口和 macOS/Linux CLI。不要加入 CDN、数据库、Web 框架、构建链、嵌入式 AI、API Key、LAN/公网模式或宽泛文件/进程操作。
9. 读取 [测试与浏览器验收](references/testing-and-browser-acceptance.md)，先运行确定性测试，再完成真实浏览器验收。需要具体数据形状时读取 [中性示例](references/neutral-example.md)，只借用合同，不复制业务内容。

## 后续维护

1. 从项目注册表定位与当前讨论主题唯一匹配的图；多张图匹配时先询问，不得猜测。
2. 仅在正在讨论该图主题时读取其 `unread_by_ai` 想法；无关主题不得扫描想法。实际读取成功后，使用受验证的 `update-idea-state` 为所读内容版本追加不可变回执，并向用户报告条数。
3. 与用户讨论想法；`read_by_ai` 只表示已读，`processed` 只表示讨论闭合，二者都不等于正式确认，想法也不得自动晋升为决定。
4. 用户对当前主题作出无歧义确认后，自动准备 Markdown、正式决策以及可选想法关联的联合候选，不再要求用户重复说“更新图”。按 [生命周期与 Markdown 同步](references/lifecycle-and-markdown-sync.md) 和 [本地安全与并发](references/local-security-and-concurrency.md) 运行 `validate` 与 `publish-decision`。
5. 出现指代歧义、来源漂移、未恢复事务、不安全路径、当前文件哈希变化或多图匹配时立即停止同步，保留上一份有效数据并说明冲突。
6. 更新后运行 [测试与浏览器验收](references/testing-and-browser-acceptance.md) 中与改动相称的回归检查；已打开页面应刷新且尽量保留筛选、折叠、选择和缩放状态。

## 审计与修复

1. 读取全部六份合同引用；若需要构造隔离样例，再读取 [中性示例](references/neutral-example.md)。视觉偏差按 [统一视觉设计合同](references/visual-design-contract.md) 与通用骨架核对。
2. 先只读核对注册表、配置、台账、Markdown 标记、依赖资产、运行时所有权和测试证据，明确实际偏差再修改。
3. 修复必须保持项目内路径、历史、revision、哈希和最后有效快照；不得用重建整个工具掩盖局部故障，不得结束未知进程。
4. 若存在未恢复事务，先按事务日志恢复或报告外部冲突，再提供服务或开始新写入。

## 验证与交付

按 [测试与浏览器验收](references/testing-and-browser-acceptance.md) 分别记录 Python、Node/静态、服务探测和真实浏览器证据；HTTP 200 不能单独证明完成。交付时报告项目内文件、启动方式、自动测试、浏览器验收、已知限制和未解决冲突；除非用户另行授权，不提交、不推送、不发布。

## 不可突破的边界

- 网页和 HTTP 只读正式决定；只有用户授权后的本地维护命令可以更新正式决定与 Markdown。
- 网页只对纯文本想法提供限定路径、字段、状态和大小的本地写入。
- 每个生成项目必须自包含，离开本 Skill 所在目录后仍能启动、维护和验收。
- 只使用本 Skill 自带的去业务化视觉骨架，不把现有业务页面、示例目录或其他项目当作运行时模板来源。
