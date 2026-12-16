# 创作者快速入门：本地清单与预览包

在 Frontier Hub 项目根目录使用 Python 3.10 或以上；无需 Godot，也不需要安装游戏。Windows PowerShell 5.1 重定向默认不是 UTF-8，请用支持 UTF-8 的终端，或直接把下方模板另存为 UTF-8。

```text
python -m tools.mod_creator template studio.flax > flax.json
python -m tools.mod_creator validate flax.json
python -m tools.mod_creator pack flax.json studio.flax.zip
```

```json
{"schema":1,"id":"studio.flax","version":1,"default_enabled":false,"provider":"content","requires":{}}
```

ID 使用非保留的 `author.name`；发布新版本时递增整数 `version`。依赖可写为 `"requires":{"garden.flax":1}`，含义是需要这个 MOD 的版本 1；打包不会下载、安装或解析外部依赖。可参考 [植物示例](../fixtures/mods/garden.flax.json) 和 [配方示例](../fixtures/mods/garden.mill.json)。预览识别 `plants`、`recipes` 和 `work_time_factor` 字段，只做平台级外壳校验，具体内容由目标游戏的 SDK 和运行时验证。

ZIP 只包含规范化 MOD JSON 和带 SHA-256 的单项 `catalog.json`，没有脚本、资产、存档、配置档或发布签名。相同 JSON 数据的键顺序或缩进不同仍生成同一预览包；不会覆盖已有 ZIP。输出摘要用于识别内容，不代表可发布或可信任。单项目录可交给平台现有的本地 profile 工具进一步检查；此包尚不能从启动器导入，未验证任何游戏加载，不要把预览包发布为可玩的 MOD。


## 复用一组本地预览配置

先将每个 ZIP 导入各自的私有库，保存导入时输出的 SHA-256。建立 JSON 文件，例如：

```json
{"schema":1,"pins":{"studio.flax":{"version":1,"sha256":"填写导入结果中的64位摘要","enabled":true}}}
```

运行 `python -m mods.library_profiles 私有库目录 预览配置.json`，可得到依赖优先的有序列表。
不同配置可以对同一 MOD 使用不同版本和摘要。缺依赖、旧摘要或清单不匹配会明确报错。
这只生成预览计划，不启用内容，不读取或改写任何游戏或存档。
