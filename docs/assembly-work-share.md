# Assembly 一份作品包的本地验收

这是开发期离线验证工具，当前组装器尚不支持从窗口直接打开作品包。
玩家版导入入口待打磨，不要求普通玩家使用命令行。

A 从现有组装器保存作品（可以附两位侦察员的名字）。从仓库根目录打包：

```sh
python -m experiments.assembly.tools.share_assembly pack "A/作品.json" "作品.mira-assembly.zip"
```

B 只需收到 `作品.mira-assembly.zip`；先在适配了同一批组件的本地预览中验证导入：

```sh
python -m experiments.assembly.tools.share_assembly unpack "作品.mira-assembly.zip" "B/收到的作品"
```

输出目录不能已存在。用现有 **打开已有组合…** 打开新目录的
`composition.json`，点击试玩。若想改动，用 **另存为新组合…** 生成任意新文件，
不用去找或编辑 A 的原件。可选名字附件已经放在同一个目录，不需要手工配对。
导入不会启动程序，也不会更改收到的包或旧存档。

作品包只容纳经现有规则验证的 v1/v2 组合，以及可选纯展示附件。内部成员固定为
`composition.json` 和 `composition.json.names.json`，不接受普通自制 ZIP、链接、
重复名、压缩数据、存档、二进制、脚本或其它文件；总量上限 32 KiB。该工具的写入
是规范的未压缩 ZIP；前后额外字节或非规范记录会被拒绝。它不做签名、发布、组件
下载或信任授权，也不替代完整游戏。

内核验证以 B 的隔离目录只收一份包为起点，移除的是 A 的一次性测试目录，
并实跑收到的版本与 B 另存的改版。B 的包、原配置和名字附件须逐字节不变。
