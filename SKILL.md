---
name: sandbox-passthrough
description: 在 Sandboxie 沙盒内自动化完成 Office 训练题（exercise）所需的互操作能力：宿主直读覆盖层、经 Sandboxie MCP 或 Start.exe 在盒内执行命令、盒内 COM 与无界面保存、跨盒文件与端口。面向反复练手用的训练题，不用于有监考、成绩认定或资格效力的测评。Use when a training exercise inside a Sandboxie box has to be completed without driving the GUI, when sandboxed files must be read or written from the host, when a COM ProgID is only registered inside the box, or when sandbox changes appear not to take effect.
---

# Sandboxie 应用互操作

## 一句话

**让盒内的应用干活，但不要它的界面。**

主要场景是沙盒内的 Office 训练题自动化：题目和软件都在盒里，脚本在宿主。
文档格式的具体读写属于另一层，见 [`office-doc-automation`](../office-doc-automation/)。
本仓库只管把文件、命令和应用调用送进盒内。

面向**训练题**——为了掌握操作而反复练的题，省掉的是同一套机械操作再手打一遍。
若这道题的结果会被用来认定能力（成绩、证书、录用、监考下的考核），不要用。

三种手段，按成本从低到高：

| 手段 | 何时用 | 成本 |
|---|---|---|
| 穿透：宿主直读覆盖层 | 只动文件 | 最低，无进程 |
| 通道：MCP `box_run` 或 `Start.exe` | 必须盒内执行 | 中，一次进程 |
| 原生：盒内 COM | 要应用语义（保存、重算） | 最高，起应用 |

绝大多数任务停在第一或第二层。第三层只在前两层做不到时用。

## 先做判断

按顺序回答五个问题：

1. **只需改文件，还是要应用参与？** 只改文件 → 穿透，结束。
2. **文件在哪？** 盒内应用看到的虚拟路径，实际可能在覆盖层或宿主原路径。
   用 `scripts/resolve_workcopy.py` 判定，它会打印命中来源。
3. **有进程持有它吗？** 有就先关掉，否则宿主写入得到共享冲突。
4. **要盒内执行吗？** 是 → 先看 Sandboxie MCP 可用否，不可用再退 `Start.exe`。
5. **需要应用语义吗？** 需要 → 盒内 COM，注意 ProgID 可能只在盒内注册。

## 穿透：只动文件时

```bash
python scripts/resolve_workcopy.py "D:\work\data\report.xlsx"
# 命中覆盖层: C:\Sandbox\<user>\<box>\drive\D\work\data\report.xlsx
```

拿到真实路径后用普通文件 API 读写。覆盖层是普通 NTFS 目录，不是虚拟磁盘。

**必须看命中来源。** 改错副本的症状是"改动没生效"，与写入失败无法区分。

细节见 `references/passthrough-mode.md`。

## 通道：必须盒内执行时

### 首选 Sandboxie MCP

如果会话里挂了 `sandboxie` MCP 服务，用 `box_run`：

```
box_run(box=<box>, command="<单行命令>", reason="<一句话说明>")
```

优点：

- **无需自建轮询机制**，工具返回即结果
- 命令原样呈现给用户确认，不会静默执行
- 与 `box_processes`、`trace_query` 等工具联动，排查有据

限制：

- 必须是**单行命令**，含换行的会被拒（用户需要能一眼读完）
- 需要先 `pair` 授权
- 未装 MCP 时不可用

### 降级：Start.exe 批处理注入

```bash
python scripts/sbx_exec.py --box <box> --outdir <PROBE_DIR> -- dir "<PATH>"
```

写批处理到覆盖层 → `Start.exe` 拉起 → 轮询完成标记读回输出。

这条路的四个坑都封装在脚本里：Git Bash 改写 `/box` 参数、宿主写入后盒内
1–3 秒可见性延迟、盒内 stdout 不回传、`/wait` 在部分控制台应用上挂起。

细节见 `references/sandboxie-bridge.md`。

## 原生：需要应用语义时

盒内应用的 ProgID 宿主通常**看不到**（注册在 `RegHive` 覆盖里）。宿主
`Dispatch` 报"无效的类字符串"，这不是权限问题，是注册位置问题。

```powershell
# 必须在盒内执行
$app = New-Object -ComObject <ProgId>
$doc = $app.Documents.Open($Path)
$doc.Saved = $false      # 强制 dirty，否则 Save() 可能是空操作
$doc.Save()
$doc.Close()
```

`scripts/com_save.ps1` 是通用封装，ProgId 由参数传入。

## 与 Sandboxie MCP 的分工

MCP 覆盖的是**沙盒管理**，本仓库覆盖的是**盒内应用操作**。两者互补：

| 任务 | 用谁 |
|---|---|
| 看有哪些盒、盒内跑什么 | MCP `box_list` / `box_processes` |
| 盒内执行一条命令 | MCP `box_run`（优先）或 `sbx_exec.py` |
| 读盒内文件 | 本仓库 `resolve_workcopy.py` |
| 查某个操作被拦在哪 | MCP `trace_query` |
| 改盒配置 | MCP `box_apply_changes` |
| 沙盒报错诊断 | MCP `kb_match` / `log_query` |

**排查顺序**：先用 MCP 看状态和 trace，再动手。很多"操作失败"其实是策略
拦截，`trace_query` 一眼就能看出来，不必猜。

## 硬规则

1. **不要因为宿主原路径不存在就判断文件不存在。** 盒内新建的内容只在覆盖层。
2. **宿主刚写入的文件，盒内 1–3 秒后才可见。** 首次失败不要立刻判定不支持。
3. **Git Bash 会改写 `/box:` 参数。** 调 `Start.exe` 必须关掉 MSYS 路径转换。
4. **盒内 stdout 不回传。** 必须重定向到覆盖层文件再读。
5. **ProgID 只在盒内注册时，宿主 `Dispatch` 报"无效的类字符串"。** 只能注入。
6. **覆盖层不是持久存储。** 箱终止、清空、快照恢复都可能丢弃内容。
7. **文件被占用时不要重试写入。** 应用会一直持有句柄，重试只会把共享冲突
   变成数据损坏风险。
8. **优先用 MCP 的只读工具排查，再动手改。** `trace_query` 与 `log_query`
   能省掉大量猜测。
9. 破坏性操作前确认：路径变量非空、不含通配符、`Test-Path` 为真。

## 资源

| 文件 | 用途 | 读取时机 |
|---|---|---|
| `references/passthrough-mode.md` | 覆盖层直连、路径判定、生命周期、退回条件 | 每次任务开始 |
| `references/sandboxie-bridge.md` | 注入、时序、盒内 COM、网络、故障对照 | 穿透失效时 |
| `scripts/resolve_workcopy.py` | 三段式路径判定 | 定位文件 |
| `scripts/sbx_exec.py` | 宿主向盒内注入命令并回传输出 | 无 MCP 时 |
| `scripts/com_save.ps1` | 盒内无界面强制保存 | 需要应用原生语义时 |

## 快速命令

```bash
# 1. 定位真实路径
python scripts/resolve_workcopy.py "D:\work\data\report.xlsx"

# 2. 有 MCP 时：直接 box_run（见上）
# 3. 无 MCP 时：注入
python scripts/sbx_exec.py --box <box> --outdir <PROBE_DIR> -- dir "<PATH>"
```