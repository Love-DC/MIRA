# Assembly Field：只改两位侦察员的名字

这是源码夹具，不是已发游戏的名字编辑器。作者只需修改
[`river-names.json`](../tests/fixtures/assembly_scout_names/river-names.json)
中两段名字文本；无需更改原游戏组合、引擎、地形、寻路或迷雾。
[另一份名字样本](../tests/fixtures/assembly_scout_names/ridge-names.json)
作为对照，两份数据只应在姓名上不同。

夹具只读这两个固定源文件，每份只接受一个两元素姓名列表。姓名限制为
1–16 字，允许常用字母、汉字、数字和少量分隔符；拒绝额外字段、路径、
脚本字段和换行等控制字符。它把文字显示在真实侦察员旁，不拦截鼠标，
并逐帧对比无名/两个姓名样本的移动、雾可见范围和存档槽。已有存档
与官方旧组合文件的字节不变。

Linux 可在仓库根目录执行：

```sh
export XDG_DATA_HOME="$(mktemp -d /tmp/mira-slots-scout-XXXXXX)"
godot --headless --path experiments/assembly --script res://scout_names_fixture_test.gd
```

若有可用 X11 窗口，可去掉 `--headless` 并设置
`MIRA_SCOUT_NAME_RENDER=1`，将三张对照截图写到该一次性配置目录的
`user://` 中。正式样机和现有 JSON/存档协议不读取这些文件。
