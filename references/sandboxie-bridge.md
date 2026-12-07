# 沙盒桥接：注入、COM、时序

> **适用条件：仅在穿透模式失效时使用。**
>
> 默认路径是宿主直接读写覆盖层（见 `passthrough-mode.md`）。本文的注入与
> 沙盒内 COM 是更慢的备选，用于以下情形：消费者读应用内存、ProgID 只在
> 沙盒注册表、覆盖层带删除标记、需要沙盒内端口。

## 路径模型

设沙盒为 `<box>`，当前用户为 `<user>`：

| 视角 | 路径 | 说明 |
|---|---|---|
| 宿主原路径 | `<HOST_PATH>` | 沙盒内新建内容通常不在这里 |
| 覆盖层根 | `<SANDBOX_ROOT>\<user>\<box>\` | 含 `drive\C`、`drive\D`、`user\`、`FilePaths.dat`、`RegHive` |
| 宿主看覆盖层 | `<SANDBOX_ROOT>\<user>\<box>\drive\<DRIVE>\...` | 宿主可读写 |
| 沙盒虚拟视图 | `<SANDBOX_PATH>` | 沙盒内进程看到的合并视图 |

先列覆盖层，再确认原路径。**不要因为宿主原路径不存在就判断文件不存在。**

## 向沙盒注入进程

```
<Start.exe> /box:<box> /silent cmd.exe /c <command>
```

`scripts/sbx_exec.py` 已封装完整流程（写批处理 → 拉起 → 轮询输出）。

要点：

- `/silent` 避免多余窗口。
- `/wait` 在部分控制台应用上挂起，优先用完成标记轮询。
- 目标为 PowerShell 时，用 `cmd.exe /c "powershell -NoProfile -ExecutionPolicy Bypass -File ..."` 包一层更稳。
- 参数含反斜杠时，Git Bash 里用单引号保护。

## 文件可见性时序

宿主刚写入覆盖层的文件，沙盒内进程可能 1–3 秒后才可见。表现为脚本刚创建
就执行会返回 1 且无输出。

做法：写入 → 等 1–3 秒 → 沙盒内先 `type`/`dir` 校验 → 再执行。

不要因为一次失败就判定 Sandboxie 不支持执行脚本。

## 覆盖层生命周期

- 默认 copy-on-write。沙盒内修改落在覆盖层，宿主原路径不变。
- `FilePaths.dat` 记录删除/重命名标记。宿主直接改内容绕过这些标记，极端情况
  下出现"文件在覆盖层但沙盒视图看不到"。
- `AutoRecover=y` 时，RecoverFolder 在箱终止时可能被移出覆盖层。
- 箱终止、清空、快照恢复都可能替换或丢弃工作副本。**重要产物及时复制到宿主。**

## 沙盒内 COM

沙盒内注册表可见的应用 ProgID，宿主通常**看不到**。宿主 `Dispatch` 会得到
`无效的类字符串`，因为 ProgID 注册在 `RegHive` 覆盖里。

诊断方法：

```python
import win32com.client as win32
try:
    win32.Dispatch("Some.Application")
except Exception as exc:
    print(exc)   # 无效的类字符串 = 只注册在沙盒里
```

此时必须注入沙盒内执行。无界面保存的通用模式：

```powershell
$app = New-Object -ComObject <ProgId>
if ($app.Documents.Count -gt 0) { throw "已有文档，停止" }
$app.Visible = $false
$doc = $app.Documents.Open($Path)
$doc.Saved = $false      # 强制 dirty
$doc.Save()
$doc.Close()
if ($app.Documents.Count -eq 0) { $app.Quit() }
```

要点：

- 打开后直接 `Save()` 可能是空操作；先置 `Saved = $false`。
- 不要对用户已打开的共享实例直接 `Quit()`；用 `Documents.Count` 保护。
- 跨沙盒 COM 不可靠；脚本应注入沙盒内运行，不要在宿主直接操作。

`scripts/com_save.ps1` 是可复用的保存脚本，ProgId 由参数传入。

## 网络命名空间共享

Sandboxie 不隔离网络。实测：

- 沙盒内监听 `127.0.0.1:<port>`，宿主 `Test-NetConnection` 返回 True；
- 若沙盒内应用以调试端口启动，宿主可直接访问 CDP。

端口未开时，先确认应用启动参数，不要先怀疑网络隔离。

## 故障对照

| 现象 | 可能原因 | 处理 |
|---|---|---|
| `Start.exe` 返回 127 | Git Bash 改写 `/box`；或目标不存在 | 加 `MSYS_NO_PATHCONV=1`；用绝对路径 |
| 返回 1 且无输出 | 宿主刚写文件，沙盒内尚不可见；或语法错误 | 等 1–3 秒；先 `type` 校验；重定向 stderr |
| PowerShell 启动失败 | 直接以 `powershell.exe` 为目标不稳 | 用 `cmd.exe /c "powershell ..."` 包一层 |
| 沙盒内看不到文件 | 写到了宿主原路径；或删除标记冲突 | 写覆盖层路径；沙盒内 `dir` 校验 |
| 宿主 ping 通但端口不通 | 目标进程没监听 | 查启动参数与 `netstat` |
| 文件写入报共享冲突 | 沙盒内应用持有写锁 | 关闭文档，或改用 COM 保存 |
| `无效的类字符串` | ProgID 只在沙盒注册表 | 注入沙盒内执行 |

## 安全边界

- 只操作授权范围内的沙盒与文件。
- 修改业务文件前先备份到工作区。
- 清理自己创建的探针文件时，移到归档子目录，不删除用户原文件。