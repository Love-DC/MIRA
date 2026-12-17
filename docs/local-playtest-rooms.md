# 本地双体验房验收

在仓库根目录运行：

```sh
python -m unittest discover -s tests -p test_session_loopback.py -v
```

同一个公开棋盘测试程序在两个独立回环端口同时运行。每房绑定指定构建、
规则文件摘要和独立临时邀请。没有邀请、拿另一房邀请，或使用另一房构建
都会在落子前被拒绝。测试随后用四个各自独立的客户端完成两房，
核对每间房的棋盘和单独的结果文件。

测试仅监听 `127.0.0.1`，不使用官方账号、真实游戏、外部服务器或公网。
临时邀请只用于这一实验；线路上没有生产级认证或加密。结果文件只记录
一次已完成的对局，不可覆盖已有路径，也不是正式存档、断线恢复、
房间重启续玩或持久数据库。测试完成会关闭子进程并清理临时目录。

## 不联机也能隔离体验存档：同一个 Assembly 组合开两份 Linux 环境

上面的棋盘验收只验证房间结果。另有一项实际使用公开 Assembly 存档的
隔离验收：组合和槽名完全相同，但两个进程从不同 Godot 用户数据根启用。
从仓库根目录用 Godot 4.7.2 运行，不需要账号或 UF：

```sh
trial="$(mktemp -d)"
python experiments/assembly/tools/compose_demo.py derive --terrain canal_crossings \
  --routes external --fog shadow_fog --output "$trial/selection.json"

launch_playtest() {
  case "$1" in a|b) ;; *) return 2 ;; esac
  profile="$trial/profile-$1"
  mkdir -p "$profile/home" "$profile/data" "$profile/config" "$profile/cache"
  HOME="$profile/home" XDG_DATA_HOME="$profile/data" \
  XDG_CONFIG_HOME="$profile/config" XDG_CACHE_HOME="$profile/cache" \
    godot --path experiments/assembly -- --composition "$trial/selection.json"
}

launch_playtest a
launch_playtest b
```

每次关闭窗口后才执行下一条。A 先下达任务、按 F5 保存并退出。B 首次按 F9
不应读取 A 的位置；移动到不同地点、F5 保存并退出。随后在同一个终端分别
再次运行 `launch_playtest a` 和 `launch_playtest b`，进场按 F9，
应分别恢复这两次体验进度。要复开已有体验，沿用原临时路径，不要重新设置
`trial`；正常游戏的目录不需要复制、移动或清理。

实际验收使用四个独立的 Linux Godot 进程和引擎输入事件。A 恢复到
`[(25,11),(5,6)]`，中继为 1/2；B 恢复到 `[(8,4),(5,6)]`，中继为 0/2。
两份 v1 存档的槽名一致但内容不同，引擎报告的用户数据和槽都位于各自临时根。
这只验证 Linux 的 HOME/XDG 隔离，不代表 Windows、任意游戏的存档策略、
房间断线接续或在线体验服已经完成。
