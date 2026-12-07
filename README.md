# sandbox-passthrough

在 Sandboxie 沙盒中高效读写文件与注入进程。

## 这个仓库解决什么

Sandboxie 的文件系统是覆盖层重定向，不是虚拟磁盘。这带来一个常被忽略的
事实：**宿主可以直接读写沙盒内的文件**，因为覆盖层就是普通 NTFS 目录。

大多数跨沙盒自动化的做法是注入进程、走 RPC、或者驱动 GUI。这些都能work，
但都比直接读写慢一个数量级。本仓库把「直接读写」形式化为主路径，把注入
作为覆盖其盲区的兜底。

两个正交的能力：

| 能力 | 解决什么 | 入口 |
|---|---|---|
| 穿透 | 文件在哪、怎么直接改 | `resolve_workcopy.py` |
| 注入 | 必须由沙盒内进程执行时怎么办 | `sbx_exec.py` |

## 安装

无需安装。Python 3.10+ 即可，无第三方依赖。

```bash
git clone <REPO_URL>
cd sandbox-passthrough
python scripts/resolve_workcopy.py "D:\work\data\report.xlsx"
```

可选依赖：

| 依赖 | 用途 | 缺失时 |
|---|---|---|
| Sandboxie-Plus | 注入能力 | 穿透仍然可用 |
| pywin32 | 沙盒内 COM 调用 | 仅影响 `com_save.ps1` 的宿主侧封装 |

## 用法

### 定位真实路径

```bash
python scripts/resolve_workcopy.py "D:\work\data\report.xlsx"
# 命中覆盖层: C:\Sandbox\<user>\<box>\drive\D\work\data\report.xlsx

python scripts/resolve_workcopy.py "D:\work\data\report.xlsx" --json
```

三段式判定：覆盖层 → 宿主原路径 → 在覆盖层新建。识别靠盘符之后的尾巴，
因为盘符与箱名都会随会话变化。

### 向沙盒注入命令

```bash
python scripts/sbx_exec.py --box <box> --outdir <PROBE_DIR> -- dir "<PATH>"
```

写批处理到覆盖层，`Start.exe` 拉起，轮询完成标记读回输出。

### 沙盒内强制保存

```powershell
Start.exe /box:<box> /silent cmd.exe /c "powershell -NoProfile -File com_save.ps1 -Path <PATH> -ProgId <ProgId>"
```

`Saved=$false` 是关键：打开后直接 `Save()` 可能是空操作。

## 设计取舍

**为什么穿透是默认，注入是兜底。** 穿透省掉进程拉起和跨进程传参，快一个
数量级，且失败模式简单（文件不存在、被占用），比注入的失败模式（时序、
路径改写、输出丢失）好排查。

**为什么不提供一个统一抽象层。** 两者适用条件互斥且明确：能穿透就穿透，
穿透做不到的四类情形才注入。强行统一会掩盖这个判断，反而让人在不该注入
的时候注入。

**为什么路径判定要打印来源。** 改错副本的症状是"改动没生效"，与写入失败
无法区分。把来源打出来，这个问题从"排查"降级为"看一眼"。

## 边界

本仓库只处理**文件与进程**层面。它不知道文件内容是什么格式，也不知道
读它的是什么应用。文档格式的读写属于另一层，见
[`office-doc-automation`](<LINK>)。

两者正交配合：

```
resolve_workcopy.py  →  真实路径
        ↓
按格式读写该路径（另一层）
        ↓
注入仅在需要应用原生语义时
```

## 已知限制

- 覆盖层带删除/重命名标记时，宿主直接改名会绕过标记。改内容不受影响。
- 沙盒内 COM 的 ProgID 宿主不可见，必须注入。
- Windows 专用（Sandboxie 本身如此）。