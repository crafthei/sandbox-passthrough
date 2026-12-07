---
name: sandbox-passthrough
description: 在 Sandboxie 沙盒中高效读写文件与注入进程：把覆盖层当普通目录直接操作、三段式路径判定、Start.exe 注入与时序、沙盒内 COM。Use when working with files inside a Sandboxie box from the host, when a sandboxed app's data must be read or written without driving its GUI, when a COM ProgID is only registered inside the box, or when sandbox file changes appear not to take effect.
---

# Sandboxie 穿透与内联操作

## 一句话路径

```
穿透优先：宿主直接读写覆盖层
     ↓ 不适用时
注入兜底：Start.exe 在沙盒内执行
```

两条路解决的是同一个问题：**如何在不操作 GUI 的前提下，让沙盒内的文件
变成你想要的样子**。穿透更快也更好验证，所以是默认；注入覆盖穿透做不到的
四类情形。

## 先做判断

按顺序回答四个问题：

1. **文件在哪个位置？** 沙盒内应用看到的是虚拟路径，实际可能在覆盖层或
   宿主原路径。用 `scripts/resolve_workcopy.py` 判定，它会打印命中来源。
2. **有进程持有它吗？** 沙盒内应用可能正打开着该文件。有就先关掉，否则
   宿主写入会得到共享冲突，错误信息看起来像权限问题。
3. **消费者读磁盘还是读应用内存？** 读磁盘就能穿透；读应用内存必须先让
   沙盒内应用保存。
4. **需要沙盒内的 COM 或端口吗？** 需要就走注入，见
   `references/sandboxie-bridge.md`。

## 穿透：默认路径

```bash
python scripts/resolve_workcopy.py "D:\work\data\report.xlsx"
# 命中覆盖层: C:\Sandbox\<user>\<box>\drive\D\work\data\report.xlsx
```

拿到真实路径后，用普通文件 API 读写即可。没有桥接、没有注入、没有跨进程
传参——覆盖层就是普通 NTFS 目录。

**必须看命中来源。** 改错副本是这类任务最贵的错误：文件改对了，下游读的是
另一份，症状表现为"改动没生效"，很容易误判成写入失败。

细节见 `references/passthrough-mode.md`：路径判定规则、覆盖层生命周期、
四类必须退回注入的情形。

## 注入：兜底路径

```bash
python scripts/sbx_exec.py --box <box> --outdir <PROBE_DIR> -- dir "<PATH>"
```

写批处理到覆盖层 → `Start.exe` 拉起 → 轮询完成标记读回输出。

用于四类穿透做不到的情形：消费者读应用内存、ProgID 只在沙盒注册表、
覆盖层带删除标记、需要沙盒内端口。

细节见 `references/sandboxie-bridge.md`：时序、COM 保存模式、网络共享、
故障对照表。

## 硬规则

1. **不要因为宿主原路径不存在就判断文件不存在。** 沙盒内新建的内容只在
   覆盖层里。
2. **宿主刚写入的文件，沙盒内 1–3 秒后才可见。** 首次失败不要立刻判定
   不支持。
3. **Git Bash 会改写 `/box:` 参数。** 调 `Start.exe` 必须关掉 MSYS 路径
   转换。
4. **沙盒内的 stdout 不回传。** 必须重定向到覆盖层文件再读。
5. **ProgID 只在沙盒注册表时，宿主 `Dispatch` 报"无效的类字符串"。**
   这不是权限问题，是注册位置问题，只能注入。
6. **覆盖层不是持久存储。** 箱终止、清空、快照恢复都可能丢弃内容，
   重要产物及时复制到宿主。
7. **文件被占用时不要重试写入。** 应用会一直持有句柄，重试只会把共享冲突
   变成数据损坏风险。
8. 破坏性操作前确认：路径变量非空、不含通配符、`Test-Path` 为真。

## 资源

| 文件 | 用途 | 读取时机 |
|---|---|---|
| `references/passthrough-mode.md` | 覆盖层直连、路径判定、生命周期、退回条件 | 每次任务开始 |
| `references/sandboxie-bridge.md` | 注入、时序、沙盒内 COM、网络、故障对照 | 穿透失效时 |
| `scripts/resolve_workcopy.py` | 三段式路径判定 | 定位文件 |
| `scripts/sbx_exec.py` | 宿主向沙盒注入命令并回传输出 | 需要沙盒内执行时 |
| `scripts/com_save.ps1` | 沙盒内无界面强制保存 | 需要应用原生语义时 |

## 快速命令

```bash
# 1. 定位真实路径
python scripts/resolve_workcopy.py "D:\work\data\report.xlsx"

# 2. 需要沙盒内执行时
python scripts/sbx_exec.py --box <box> --outdir <PROBE_DIR> -- dir "<PATH>"

# 3. 沙盒内强制保存（ProgId 按需替换）
#    Start.exe /box:<box> /silent cmd.exe /c "powershell -File com_save.ps1 -Path <PATH> -ProgId <ProgId>"
```