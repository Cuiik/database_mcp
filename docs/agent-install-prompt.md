# 让 Agent 安装 Database MCP

将下方提示词复制到 Codex、Cursor、Claude Code、WorkBuddy 或智能交付平台。已知客户端、系统或安装目录时，可以直接填在提示词末尾。未填写的信息由 Agent 按需询问。

```text
请帮我在本机安装并配置 Database MCP 和 database-mcp Skill。
仓库地址 https://github.com/Cuiik/database_mcp.git

请先确认我使用的 Agent 客户端（Codex、Cursor、Claude Code、WorkBuddy 或智能交付平台）、安装目录和需要连接的数据库类型。已经知道的信息不用重复询问。数据库类型可选 Oracle、达梦、MySQL、SQL Server、PostgreSQL，允许多选。

1. 检查本机 Git、Python 3.11/3.12、uv 和目标客户端是否可用。缺少依赖时说明具体安装步骤，涉及系统安装时先让我处理或确认。私有仓库需要我已有 GitHub 访问权限。
2. 在我指定的位置克隆仓库。如果已有该仓库，检查远端和未提交改动，安全时用 fast-forward 更新。发现本地改动或分叉时保留现场并告诉我处理选择，不要强制覆盖。
3. 阅读仓库 README.md、docs/installation.md、对应的 docs/clients/ 文档和 .agents/skills/database-mcp/。在仓库根目录执行 uv sync，并为每个选中的数据库添加 --extra oracle、--extra dameng、--extra mysql、--extra sqlserver 或 --extra postgres。按安装文档检查驱动的系统依赖。
4. 安装完整 Skill 目录，保留 references/。Codex、Cursor 和智能交付平台使用用户级 ~/.agents/skills/database-mcp/；Claude Code 使用 ~/.claude/skills/database-mcp/。WorkBuddy 按 Connector 流程将完整目录放到 skills/database-mcp/，必要时引导我完成客户端界面操作。覆盖已有 Skill 前先比较并备份。
5. 按所选客户端的文档注册本机 STDIO MCP，优先使用用户级配置。先备份现有配置，保留其它服务；同名服务存在时展示差异并询问是否替换。使用本机绝对路径及正确的 Python 环境，确保选定的驱动可用。智能交付平台按其桥接文档处理注册位置和只读选项。
6. 不要把数据库密码发到聊天或写入共享配置。首次配置数据库时列出两种方式供我选择（1）本地配置文件加系统凭据库（2）私有环境变量。使用本机隐藏输入或系统凭据工具保存密码；连接名称冲突时说明覆盖影响并询问。
7. 说明需要重载或重启客户端。确认 MCP 工具可见后调用 list_connections。若没有连接，继续引导配置。只有在我选择连接并授权只读检查且检查成功后，才报告数据库连通。最后列出安装位置、Skill 位置、MCP 注册位置、验证结果和待我完成的步骤。不要自动执行数据库写入。
```

## 使用提示

- Windows 的用户主目录通常为 `%USERPROFILE%`，macOS 可用 `~` 表示用户主目录。实际路径以本机为准。
- 同一个 Skill 可以全局安装。MCP 注册位置由客户端决定，参见 [客户端接入说明](clients/)。
- 对已有仓库升级时先检查工作区和配置，避免覆盖本地修改及用户自己的 Skill。
- 如果客户端没有执行命令或修改配置的能力，让 Agent 输出适用于当前系统的命令供你在本机运行。
