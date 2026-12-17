# MIRA Assembly Field · 第一项组件组装实验

这是一个从空白创建的独立项目。只用几何色块，不依赖 MIRA 启动器、UF、UF 素材、账号、网络或 AI。用它验证组合边界，不把它做成正式游戏。

## 操作
- 鼠标左键按住拖框选择两个单位，右键指定目的格。中部山脊有两处缺口。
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

如果已经装有 Python/Tk，可以运行 `pythonw experiments/assembly/tools/composer_ui.py`（Windows）或用 `python` 启动这份独立图形工具。选父组合、查看继承的地图/指挥/存档能力、选寻路/迷雾，再另存为新的 JSON。工具不启动游戏，也不会覆盖已有文件。目前它不打包进样机或主启动器。 默认不启动任何程序。如果你已经安装并信任某个本地 Godot，可以在打开工具时用 `--godot "C:/Path To/Godot.exe"` 显式配置它。另存成功后，只有再单独点击「试玩已保存组合」才会启动这个固定样机。也可以保持未配置，继续使用上面的命令启动。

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

`components.json` 识别本地提供者与能力；两个 `composition*.json` 选定实现。地图拥有区块格和阻挡数据；单位模块拥有坐标、选择和移动；寻路只读输入并返回步序；迷雾只返回可见格；存档只管隔离路径上的坐标快照。场景处理输入和绘制，再组合这些结果。清单只加载项目中已知本地脚本，不下载并执行代码。矩形地图和整数格约定仅供本次实验，不是通用标准。

第三方适配资料与许可：[GridSearch](upstream/GridSearch.md) · [MIT 许可证](upstream/GridSearch-LICENSE.txt)。外部模块保持出处，演示不要求安装 Python 或 NumPy。

可选的 `shadow_fog` 保持默认三格半径，但不再看穿墙。它不会替换默认的 `simple_fog`。从仓库根目录生成一个独立配置，按原有 `--composition` 启动方式试玩，例如：

```
python experiments/assembly/tools/compose_demo.py derive --fog shadow_fog --output /absolute/path/to/shadow-field.json
godot --path experiments/assembly -- --composition "/absolute/path/to/shadow-field.json"
```

按 F 关闭再开启迷雾时，会恢复此局所选的视野提供者。代码来源和 CC0 声明见 [Symmetric Shadowcasting](upstream/SymmetricShadowcasting.md)。
