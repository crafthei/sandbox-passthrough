# sandbox-passthrough

与 Sandboxie 沙盒内的应用互操作——让盒内的程序干活，但不要它的界面。

## 这个仓库解决什么

主要场景是**在 Sandboxie 沙盒内自动化完成 Office 训练题**：题目与软件都在
盒里，脚本在宿主，中间隔着一层文件系统重定向和一层注册表重定向。文档格式的
具体读写属于另一层，见 [`office-doc-automation`](../office-doc-automation/)；
本仓库只管把文件、命令和应用调用送进盒内。

面向**训练题**——为了掌握操作而反复练的题，省掉的是同一套机械操作再手打一遍。
若这道题的结果会被用来认定能力（成绩、证书、录用、监考下的考核），不要用。

这个能力本身是通用的——任何"程序在盒里、脚本在宿主"的场景都适用——但上面
那个场景决定了哪些坑值得记下来。

本仓库把这件事拆成三种手段，按成本从低到高：

| 手段 | 解决什么 | 成本 | 入口 |
|---|---|---|---|
| 穿透 | 只改文件，不要应用参与 | 最低，无进程 | `resolve_workcopy.py` |
| 通道 | 必须盒内执行一条命令 | 中，一次进程 | MCP `box_run` / `sbx_exec.py` |
| 原生 | 要应用语义（保存、重算） | 最高，起应用 | `com_save.ps1` |

**大多数任务停在第一或第二层。** 第三层只在前两层做不到时用——起一个
Office 实例要几秒，能用文件操作解决就不要起应用。

## 为什么穿透是默认

Sandboxie 的文件系统是覆盖层重定向，不是虚拟磁盘。覆盖层就是普通 NTFS
目录，宿主进程读写它不需要任何桥接。

这与虚拟机的区别值得强调：VM 里要挂共享目录或走网络，Sandboxie 不需要。
宿主和沙盒共享同一个内核、同一个文件系统命名空间。

省掉的是进程拉起和跨进程传参，那是数量级的差别；更重要的是失败模式简单
（文件不存在、被占用），比注入的失败模式（时序、路径改写、输出丢失）好排查。

## 与 Sandboxie MCP 的分工

MCP 覆盖**沙盒管理**，本仓库覆盖**盒内应用操作**：

| 任务 | 用谁 |
|---|---|
| 看有哪些盒、盒内跑什么 | MCP `box_list` / `box_processes` |
| 盒内执行一条命令 | MCP `box_run`（优先）或 `sbx_exec.py` |
| 读盒内文件 | 本仓库 `resolve_workcopy.py` |
| 查某个操作被拦在哪 | MCP `trace_query` |
| 改盒配置 | MCP `box_apply_changes` |
| 沙盒报错诊断 | MCP `kb_match` / `log_query` |

**有 MCP 就用 MCP。** `box_run` 把命令交给 Sandboxie-Plus 本身，先给用户看
确切命令行再执行，返回即结果——不需要写临时批处理、不需要轮询完成标记、
不需要清理残留。`sbx_exec.py` 是没有 MCP 时的降级路径。

`scripts/run_in_box.py` 把"用哪条路"的判断固化下来：

```bash
python scripts/run_in_box.py --box <box> --dry-run -- dir C:\
# path: "mcp"   → 去调 box_run
# path: "start" → 降级到 Start.exe 注入
# path: "none"  → 两条路都不通，报告而不是静默失败
```

## 安装

无需安装。Python 3.10+，无第三方依赖。

```bash
git clone <REPO_URL>
cd sandbox-passthrough
python scripts/resolve_workcopy.py "D:\work\data\report.xlsx"
```

可选依赖：

| 依赖 | 用途 | 缺失时 |
|---|---|---|
| Sandboxie MCP | 首选的盒内执行通道 | 降级到 `Start.exe` 注入 |
| Sandboxie-Plus | 注入能力 | 穿透仍然可用 |
| pywin32 | 盒内 COM 调用 | 仅影响 `com_save.ps1` 的宿主侧封装 |

## 用法

### 定位真实路径

```bash
python scripts/resolve_workcopy.py "D:\work\data\report.xlsx"
# 命中覆盖层: C:\Sandbox\<user>\<box>\drive\D\work\data\report.xlsx
```

三段式判定：覆盖层 → 宿主原路径 → 在覆盖层新建。识别靠盘符之后的尾巴，
因为盘符与箱名都会随会话变化。

### 盒内执行

有 MCP：

```
box_run(box="<box>", command="<单行命令>", reason="<一句话>")
```

无 MCP：

```bash
python scripts/sbx_exec.py --box <box> --outdir <PROBE_DIR> -- dir "<PATH>"
```

### 盒内强制保存

```powershell
Start.exe /box:<box> /silent cmd.exe /c "powershell -NoProfile -File com_save.ps1 -Path <PATH> -ProgId <ProgId>"
```

`Saved=$false` 是关键：打开后直接 `Save()` 可能是空操作。

## 设计取舍

**为什么不做统一抽象层。** 三种手段的适用条件互斥且明确：能穿透就穿透，
必须盒内执行才走通道，要应用语义才起 COM。强行统一会掩盖这个判断，反而
让人在不该起应用的时候起应用。

**为什么路径判定要打印来源。** 改错副本的症状是"改动没生效"，与写入失败
无法区分。把来源打出来，这个问题从"排查"降级为"看一眼"。

**为什么 MCP 优先于自建注入。** 自建注入要自己处理四个坑（参数改写、可见性
延迟、stdout 不回传、`/wait` 挂起）。MCP 把这些交给 Sandboxie-Plus 本身，
且命令先给用户确认——更少代码，更少意外。

## 边界

本仓库只处理**文件、进程、应用调用**层面。它不知道文件内容是什么格式，
也不知道读它的是什么应用。文档格式的读写属于另一层，见
[`office-doc-automation`](../office-doc-automation/)。

两者正交配合：

```
resolve_workcopy.py  →  真实路径
        ↓
按格式读写该路径（另一层）
        ↓
仅当需要应用原生语义时才起 COM
```

盒内的应用可能同时装了 Microsoft Office 和 WPS，两者的 ProgID 不同，而宿主
通常只注册了前者。识别与选择属于另一层，不在本仓库判断。

## 已知限制

- 覆盖层带删除/重命名标记时，宿主直接改名会绕过标记。改内容不受影响。
- 盒内 COM 的 ProgID 宿主不可见，必须注入。
- Windows 专用（Sandboxie 本身如此）。
- `run_in_box.py` 无法直接调用 MCP——MCP 在 agent 宿主侧，脚本只能判定
  该用哪条路并报告，实际调用由调用方完成。

## License

Apache License 2.0. See [LICENSE](LICENSE).

Copyright 2026 The sandbox-passthrough Authors.
