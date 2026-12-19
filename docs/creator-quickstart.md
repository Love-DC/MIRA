# 创作者快速入门：本地清单与预览包

在 MIRA 项目根目录使用 Python 3.10 或以上；无需 Godot，也不需要安装游戏。Windows PowerShell 5.1 重定向默认不是 UTF-8，请用支持 UTF-8 的终端，或直接把下方模板另存为 UTF-8。

```text
python -m tools.mod_creator template studio.flax > flax.json
python -m tools.mod_creator validate flax.json
python -m tools.mod_creator pack flax.json studio.flax.zip
```

```json
{"schema":1,"id":"studio.flax","version":1,"default_enabled":false,"provider":"content","requires":{}}
```

ID 使用非保留的 `author.name`；发布新版本时递增整数 `version`。依赖可写为 `"requires":{"garden.flax":1}`，含义是需要这个 MOD 的版本 1；打包不会下载、安装或解析外部依赖。可参考 [植物示例](../fixtures/mods/garden.flax.json) 和 [配方示例](../fixtures/mods/garden.mill.json)。预览识别 `plants`、`animals`、`items`、`buildings`、`recipes` 和 `work_time_factor` 字段。`animals` 和植物、配方一样须是 JSON 对象列表；MIRA 只负责打包和本地导入，不判断物种、行为或能否在特定游戏中使用。具体内容由目标游戏的 SDK 和运行时验证。

ZIP 只包含规范化 MOD JSON 和带 SHA-256 的单项 `catalog.json`，没有脚本、资产、存档、配置档或发布签名。相同 JSON 数据的键顺序或缩进不同仍生成同一预览包；不会覆盖已有 ZIP。输出摘要用于识别内容，不代表可发布或可信任。单项目录可交给平台现有的本地 profile 工具进一步检查；可通过启动器的本地预览导入或下方 CLI 进入私有库，导入不等于启用或正式发布。未接入目标游戏的预览包不应宣称可玩。


## 只交接动物清单（不安装游戏）

某些游戏的动物包要求没有 `requires` 字段；通用模板默认包含 `requires`。需要前者时可另选动物模板：

```text
python -m tools.mod_creator template studio.dune_hopper --animals > studio.dune_hopper.json
```

模板的 `animals` 是空列表。按目标游戏的动物创作说明填入内容，再用常规 `pack`
打包；MIRA 不补写未声明的 `requires`。要交给已独立安装的游戏，请从 ZIP 取出
`studio.dune_hopper.json`（即 `<id>.json`），而非 `catalog.json`、MIRA 预设或整个 ZIP。
再按目标游戏的说明放入对应 MOD 位置和启用；MIRA 不写入游戏目录，也不会替你启用。

## 只交接物品清单（不安装游戏）

`python -m tools.mod_creator template studio.stamped_clay --items` 生成空的 `items` 对象列表。可以按目标游戏的作者接口填写对象，例：`{"id":"studio.clay_token","name":"Clay token"}`。是否接受该 ID、物品名称或可选营养值，以目标游戏校验为准；MIRA 只负责格式、打包和本地导入，不判断能否食用，不安装游戏或启用 MOD。

## 只交接建筑数据（不安装游戏）

`python -m tools.mod_creator template studio.paper_building --buildings` 生成含空 `buildings` 列表的数据模板。MIRA 只核对它是对象列表并保留其中的数据；不判断建造账单、占地、材料或玩法。请按目标游戏的作者接口填写；平台打包和本地导入不等于游戏支持，也不会安装、运行或启用 MOD。

## 复用一组本地预览配置

先将每个 ZIP 导入各自的私有库，保存导入时输出的 SHA-256。建立 JSON 文件，例如：

```json
{"schema":1,"pins":{"studio.flax":{"version":1,"sha256":"填写导入结果中的64位摘要","enabled":true}}}
```

运行 `python -m mods.library_profiles 私有库目录 预览配置.json`，可得到依赖优先的有序列表。
不同配置可以对同一 MOD 使用不同版本和摘要。缺依赖、旧摘要或清单不匹配会明确报错。
这只生成预览计划，不启用内容，不读取或改写任何游戏或存档。

## Assembly 实验：把有明确用途的 MOD 启停带进游戏

这是公开 Assembly Field 的本地数据适配，不是 UF MOD、通用玩法接口或线上发布。
在普通模板的 JSON 对象中添加以下字段，再用上面的 `pack` 命令打包：

```json
"assembly_selection": {"routes":"external","fog":null}
```

ZIP 仍只有两份 JSON。用 `python -m mods.import_package 包.zip 私有库目录` 导入，
在上一节的 pin 写入导入回执给出的 ID、版本和摘要。为同一 pin 准备启用和禁用
两份配置，分别将 `enabled` 写成 `true` 和 `false`。游戏适配器只读取经平台
校验的启用计划，用这些已随游戏提供的选项生成两个新的 Assembly 配置：

```sh
python -m experiments.assembly.tools.assembly_mod_profile /path/to/private-library /path/to/enabled.json /tmp/with-mod.json
python -m experiments.assembly.tools.assembly_mod_profile /path/to/private-library /path/to/disabled.json /tmp/without-mod.json
godot --headless --path experiments/assembly -- --composition /tmp/with-mod.json --smoke
godot --headless --path experiments/assembly -- --composition /tmp/without-mod.json --smoke
```

默认父配置使用 A* 和普通迷雾。上述启用样例应输出
`provider=external fog=false`，禁用应输出 `provider=grid_astar fog=true`。
命令不改父配置，不覆盖文件，不安装、执行或加载 MOD 脚本；去掉
`--headless` 与 `--smoke` 可进入正常试玩。Linux 例子中的输出路径需尚不存在。
`assembly_selection` 只支持 `routes` 与 `fog`，最多启用一个此类 MOD；
提供者由 Assembly 的已有目录校验，`fog:null` 表示关闭，文件路径或命令不是提供者。
这不是在已经运行的游戏里热切换；生成新配置后由玩家重新启动。

### 不用终端导出 Assembly MOD（Windows 源码预览）

将本仓库保持完整，在安装了带 Tk 的 Python 3.10 或以上、并关联了
`.pyw` 文件的 Windows 电脑上，双击
[`tools/export_assembly_mod.pyw`](../tools/export_assembly_mod.pyw)。
填写 MOD ID 和版本，选择自带的寻路与迷雾，再点 **导出 MOD ZIP…**。
窗口不会启动游戏、联网或覆盖已有文件。这个工具不随启动器安装。

导出的普通 `.zip` 是上文适配器可读的双 JSON MOD，不是 Composer 分享用
的 `.mira-assembly.zip`。可把文件交给测试者走上述导入流程；导入不等于
启用、试玩或线上发布，接收端启停仍使用上面的既有流程。
