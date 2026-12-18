# MIRA Assembly Field · 第一项组件组装实验

这是一个从空白创建的独立项目。只用几何色块，不依赖 MIRA 启动器、UF、UF 素材、账号、网络或 AI。用它验证组合边界，不把它做成正式游戏。

## 操作
- 鼠标左键按住拖框选择两个单位，右键指定目的格。按住 **Shift** 再右键，可把目的格排在当前路线之后；普通右键会更换路线。中部山脊有两处缺口。
- 右键探索未见地块时只会收到未确认提示，不会显示目的格目标圈；侦察员仍按已有寻路规则行动。
- 关闭迷雾、只选一人时，**Ctrl+右键**在空地上显示路线预览，不下令；普通右键才发令。
- 右栏 `Remaining moves` 显示两名己方侦察员各自剩余的移动格数（不是航点数）；走完或停止后显示空闲。迷雾下只要剩余路线经过未探索格，就只显示侦察中，不显示精确格数。
- **S** 停止所选侦察员，清除他们已排的移动命令；未选队友照常移动。
- **Tab** 顺序切换到一名己方侦察员，**Shift+Tab** 逆序。切换不会停止已有命令。
- **F** 卸下/装回迷雾。**P** 在原生 Godot A* 和外部 GridSearch 派生的 BFS 之间交换，下一个移动命令走新提供者。
- **F5** 保存，**F9** 读取位置。存档只写本实验的 `user://mira-assembly/selection-v1-*.json`，不保存其它游戏的内容或历史探索。

Windows 预览解压后运行 `MIRA-Assembly.exe`，无需安装 Godot。这个机器人的产物不是签名发行版；如果系统不允许运行，请停止并记录提示，不要关闭防护。

## 从公开源码重建

安装 [Godot 4.7.2](https://godotengine.org/download/archive/4.7.2-stable/)；从 MIRA 仓库根目录运行：

```sh
godot --path experiments/assembly
godot --path experiments/assembly -- --alternate
godot --headless --path experiments/assembly -- --smoke
godot --headless --path experiments/assembly -- --smoke --alternate
```

默认配置装上迷雾与内置 A*，备用配置从启动起就不加载迷雾并采用外部 BFS。实际窗口验收见仓库中的 [组装验证指南](../../docs/assembly-verification.md)。安装相同版本的官方导出模板后，用 `Windows x86_64` 或 `Linux x86_64` 预设导出，写到工作目录之外。Windows 示例：

```powershell
godot --headless --path experiments/assembly --export-release "Windows x86_64" C:/Temp/MIRA-Assembly.exe
```

## 生成和试玩自己的组合

在 Creator 点「双闸示例 → 草稿」，可以用内置双闸水道布局开始一份新草稿，不需要先打开示例，也不覆盖原示例。试着关闭迷雾，再点「试玩草稿（不保存进度）」查看自己的组合。

Windows 的 [带创作器预览安装](../../docs/windows-preview.md) 使用 `with_creator` 构建选项，常规预览不包含它。安装后从应用库顶部的「先试玩」卡片点击「打开创作器」，也可使用独立配套预览包。先点「先试玩示例」可以直接进入内置双闸水道，不需要另存、不读取或写入游戏进度，也不改变当前草稿。可直接点「试玩草稿（不保存进度）」试自己的当前组合，不会读取或写入进度；要保留组合或使用通常的进度存档，请先另存，再点「试玩已保存组合」。

**从源码直接试玩别人分享的作品（Windows）**：在 MIRA 仓库根目录运行下面一条命令，将示例路径换成你已安装的可信 Godot 4.7.2。若作品使用较新的组件，先切到与作者相同的 MIRA 源码版本。

```powershell
pythonw experiments/assembly/tools/composer_ui.py --godot "C:/Path To/Godot.exe"
```

1. 点「打开组合或作品包…」，选择收到的 `.mira-assembly.zip`。
2. 点「试玩已保存组合」。作品会在当前会话中打开，不需要手动解压、另存 JSON 或导出 EXE；内置的可替换寻路也不需要重新下载 GridSearch。

这是 Assembly 作品的试玩入口，不运行任意 MOD ZIP。想保留自己的改动时再「另存为新组合…」生成本地 JSON；想让别人打开你的组合时用「分享作品…」生成单个作品包。源码配好 Godot 后，也可用「试玩受审寻路示例」打开固定样例，不保存草稿或进度。所有试玩都必须明确点击，不覆盖原作品。

先把示例路径换成尚不存在的本地绝对路径（Windows 可用 `C:/Temp/my-selection.json`）：

```sh
python experiments/assembly/tools/compose_demo.py list
python experiments/assembly/tools/compose_demo.py derive --routes external --fog none --output /tmp/my-selection.json
godot --path experiments/assembly -- --composition /tmp/my-selection.json
```

清单仅能选择演示随附的提供者，不接受脚本或链接。清单不合法时不会回退成默认游戏。用这里的源码重新导出的版本也接受相同开关，例如 `MIRA-Assembly.exe -- --composition C:/Temp/my-selection.json`；不要与 `--alternate` 混用。存档槽由启动时选中的组件组合决定，不取决于文件名称、路径、字段顺序或排版。相同的组件选择共用一个存档，不同组合互相隔离。试玩期间按 P/F 临时切换组件不会改变存档槽。启动时不自动读取快照，按 F9 才会读取；旧的共用 `demo.json` 保留但不会自动读取或迁移。

引擎回归命令（可用 `GODOT_BIN` 指定可执行文件）：

```sh
python -m unittest discover -s experiments/assembly/tools -p test_compose_runtime.py -v
```

如果路径包含空格，请对 `--output` 和 `--composition` 的路径值加引号。

## 谁负责什么

`components.json` 识别本地提供者与能力；两个 `composition*.json` 选定实现。地图拥有区块格和阻挡数据；单位模块拥有坐标、选择和移动；寻路只读输入并返回步序；迷雾只返回可见格；存档只管隔离路径上的坐标快照。场景处理输入和绘制，再组合这些结果。清单只加载项目中已知本地脚本，不下载并执行代码。矩形地图和整数格约定仅供本次实验，不是通用标准。 要独立编写寻路提供者，见 [routes.cardinal v1 契约与验证](../../docs/assembly-routes-cardinal-v1.md)。

第三方适配资料与许可：[GridSearch](upstream/GridSearch.md) · [MIT 许可证](upstream/GridSearch-LICENSE.txt)。外部模块保持出处，演示不要求安装 Python 或 NumPy。

可选的 `shadow_fog` 保持默认三格半径，但不再看穿墙。它不会替换默认的 `simple_fog`。从仓库根目录生成一个独立配置，按原有 `--composition` 启动方式试玩，例如：

```
python experiments/assembly/tools/compose_demo.py derive --fog shadow_fog --output /absolute/path/to/shadow-field.json
godot --path experiments/assembly -- --composition "/absolute/path/to/shadow-field.json"
```

按 F 关闭再开启迷雾时，会恢复此局所选的视野提供者。代码来源和 CC0 声明见 [Symmetric Shadowcasting](upstream/SymmetricShadowcasting.md)。

开发者可在源码模式显式指定已导入 MOD 的私有库：

```sh
python -m experiments.assembly.tools.composer_ui --mod-library /absolute/private/library
```

只有指定目录才显示「本地 MOD → 草稿…」。选择已导入的版本并确认后，只会把受支持的寻路和迷雾选项应用到当前草稿；地图、任务、侦察员姓名与作品来源仍由作者控制。不会启用 MOD、修改库、自动保存或试玩。Windows 带创作器预览版如果还没有库，先在资源管理器新建一个空文件夹，再回到组装器点「选择本地 MOD 库…」选择它，然后点「导入本地 MOD ZIP…」。也可以选择已有的私有库。Windows 安装测试实际通过了选择预建空目录并导入首个 ZIP，未测试在选择器里直接点「新建文件夹」。选择只在这次打开组装器时有效；取消不更改现有选择，也不搜索任何默认目录。常规安装版不包含此功能。
