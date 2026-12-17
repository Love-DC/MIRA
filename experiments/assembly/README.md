# MIRA Assembly Field · 第一项组件组装实验

这是一个从空白创建的独立项目。只用几何色块，不依赖 MIRA 启动器、UF、UF 素材、账号、网络或 AI。用它验证组合边界，不把它做成正式游戏。

## 操作
- 鼠标左键按住拖框选择两个单位，右键指定目的格。中部山脊有两处缺口。
- **F** 卸下/装回迷雾。**P** 在原生 Godot A* 和外部 GridSearch 派生的 BFS 之间交换，下一个移动命令走新提供者。
- **F5** 保存，**F9** 读取位置。存档只写本实验的 `user://mira-assembly/demo.json`，不保存其它游戏的内容或历史探索。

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

## 谁负责什么

`components.json` 识别本地提供者与能力；两个 `composition*.json` 选定实现。地图拥有区块格和阻挡数据；单位模块拥有坐标、选择和移动；寻路只读输入并返回步序；迷雾只返回可见格；存档只管隔离路径上的坐标快照。场景处理输入和绘制，再组合这些结果。清单只加载项目中已知本地脚本，不下载并执行代码。矩形地图和整数格约定仅供本次实验，不是通用标准。

第三方适配资料与许可：[GridSearch](upstream/GridSearch.md) · [MIT 许可证](upstream/GridSearch-LICENSE.txt)。外部模块保持出处，演示不要求安装 Python 或 NumPy。
