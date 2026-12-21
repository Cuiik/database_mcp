# Database MCP

Database MCP 是一个运行在使用者本机的 Python STDIO MCP，用于安全地访问 Oracle、达梦、MySQL、SQL Server 和 PostgreSQL。客户端启动 MCP 后，数据库流量通过本机网络发送；如果数据库只能通过 VPN 访问，请在运行 MCP 的电脑上连接 VPN。

## 功能

- 查看数据库 schema、表和表结构；对简单表查询使用专用工具。
- 对达梦执行实例、空间、会话、锁、性能及运行参数的只读巡检，按检查项报告权限错误和截断。
- 使用经过校验的只读 SQL 执行复杂查询。
- 通过结构化参数执行受控的 `UPDATE`、`INSERT` 和 DDL 操作。
- 记录每次 SQL 执行尝试，并在写操作前生成要求的数据备份或变更记录。

## 环境要求

- Windows 或 macOS。
- Python 3.11 或 3.12，以及 [uv](https://docs.astral.sh/uv/)。
- 数据库和客户端驱动的系统依赖。达梦、SQL Server 等驱动可能需要额外原生库；详见[安装说明](docs/installation.md)。

## 安装和配置

在项目根目录安装核心依赖和需要的数据库驱动。以下以 MySQL 为例：

```shell
uv sync --extra mysql
```

将 `mysql` 替换为 `oracle`、`dameng`、`sqlserver` 或 `postgres`；需要多个驱动时可重复指定 `--extra`。PostgreSQL 驱动使用 Psycopg 3。

配置本地连接：

```shell
uv run database-mcp configure
```

向导会在本机收集连接信息，并通过 Windows Credential Manager 或 macOS Keychain 保存密码。也可以在本机客户端或操作系统中设置私有环境变量。连接配置、密码和凭据不要提交到 Git，也不要粘贴到聊天中。

手动启动 MCP 的命令是：

```shell
uv run database-mcp
```

日常使用通常由 Codex、Cursor、WorkBuddy、Claude Code 或智能交付平台等客户端通过 STDIO 启动和管理 MCP。客户端配置步骤见[客户端接入说明](docs/clients/)；数据库驱动、连接配置和 VPN 要在运行 MCP 的本机准备。

## 安装 Agent Skill

### 让 Agent 协助安装

将下面这段提示词发给你的 Agent。完整的选择和操作步骤见 [Agent 安装提示词](docs/agent-install-prompt.md)。

```text
请从 https://github.com/Cuiik/database_mcp.git 安装 Database MCP 和 database-mcp Skill。先确认我的客户端、安装目录和数据库类型，阅读仓库的 docs/agent-install-prompt.md 并按其中的流程操作。保留已有配置，安装完整 Skill 到对应的用户目录，按客户端注册本机 MCP，最后引导我重载并验证。密码只在本机安全输入。
```

仓库包含可分发的 Skill 源文件：[`.agents/skills/database-mcp/`](.agents/skills/database-mcp/)，包括入口 `SKILL.md` 和 `references/` 中的详细指引。Skill 用于指导 Agent 操作数据库及接入 MCP；它不会安装、注册或启动 MCP 服务，也不包含数据库连接配置或密码。

仓库当前为私有仓库；克隆前需要仓库所有者授予 GitHub 访问权限：

```shell
git clone https://github.com/Cuiik/database_mcp.git
```

Codex 和 Cursor 可从用户级 `~/.agents/skills/` 发现 Skill。进入克隆后的仓库根目录，将整个 `database-mcp` 文件夹复制过去，保留 `references/`：

```powershell
$skillRoot = Join-Path $HOME ".agents\skills"
New-Item -ItemType Directory -Force $skillRoot | Out-Null
Copy-Item -Path ".agents\skills\database-mcp" -Destination $skillRoot -Recurse -Force
```

```bash
mkdir -p "$HOME/.agents/skills"
cp -R .agents/skills/database-mcp "$HOME/.agents/skills/"
```

复制完成后重启或重新加载 Agent 客户端。WorkBuddy 使用 Connector 包装 Skill 的方式，请按 [`references/clients.md`](.agents/skills/database-mcp/references/clients.md) 中的 WorkBuddy 章节操作。Claude Code 请将整个目录复制到用户级 `~/.claude/skills/database-mcp/`，或项目级 `.claude/skills/database-mcp/`；仓库的 `.agents/skills/` 不会被 Claude Code 自动发现。MCP 注册与 Skill 安装分别配置，详见 [Claude Code 接入](docs/clients/claude-code.md)。

MCP 服务仍需在各自客户端单独注册，并在运行 MCP 的电脑上安装所需驱动、配置数据库连接；参见[安装和本地连接](docs/installation.md)及[客户端接入说明](docs/clients/)。

## Agent 使用规则

### 连接选择

- 每个新对话开始时都没有默认数据库连接。Agent 应先调用 `list_connections`，再让使用者选择连接作为当前对话默认，或仅用于本次任务。
- 当前对话明确指定另一个连接时，仅对本次任务生效；只有使用者明确要求时才更换当前对话默认。
- 这是避免不同对话误用上下文的流程约束，不会限制 MCP 中已加载的连接，也不替代数据库账号权限。
- 读操作可按最小权限原则使用只读账号。写操作必须明确选择或确认可写连接。

### 查询和写入安全

- 简单 schema、表和结构查询优先使用专用工具。
- 通用 SQL 只允许一条经过校验的只读 `SELECT` 或 `WITH ... SELECT` 查询。
- 不提供或执行删除操作，包括 `DELETE`、`DROP`、`TRUNCATE`、表重命名和删除列。
- `UPDATE`、`INSERT` 和 DDL 必须使用结构化输入；不接受原始 `UPDATE`/`INSERT`/DDL SQL 或原始 `WHERE` SQL 片段。
- 每次写入前都要确认备份目录，查询或预检影响范围，成功写出所需的 JSONL 数据备份或变更记录，再展示影响范围和预览。备份失败时不得继续。
- 每个准备好的变更组都需要单独明确确认；目标、条件、值或 DDL 变化后必须重新预检和确认。
- 新建表没有既有表数据需要导出，但仍会保存建表变更记录。

## 日志和备份

- MCP 执行日志位于项目的 `logs/database-mcp/`，保留六个月。日志记录语句执行尝试，包括被拒绝的请求；不记录凭据、绑定参数值或查询结果行，但 SQL 中直接写入的字面量可能出现在日志中。
- 写操作的数据备份和变更记录保存在使用者选定的工程目录或其他指定位置，位于 MCP 项目之外，并且不会自动清理。
- `logs/`、备份文件、查询结果和数据库导出属于本机或业务数据，不应提交到 Git。

## 文档

- [安装和本地连接](docs/installation.md)
- [Agent 安装提示词](docs/agent-install-prompt.md)
- [达梦 Skill 能力对照和巡检说明](docs/dameng-inspection.md)
- [database-mcp Skill](.agents/skills/database-mcp/SKILL.md)
- [Codex 接入](docs/clients/codex.md)
- [Cursor 接入](docs/clients/cursor.md)
- [WorkBuddy 接入](docs/clients/workbuddy.md)
- [Claude Code 接入](docs/clients/claude-code.md)

## 许可证

当前仓库没有声明许可证。将仓库设为私有不等于授予公开使用或再分发权限；公开发布或授权他人分发前，需要先确定许可证并添加 `LICENSE` 文件。
