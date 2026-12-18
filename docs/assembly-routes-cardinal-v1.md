# Assembly 寻路能力：`routes.cardinal` v1

只读这页就能给 Assembly 编写另一种寻路实现，不需要阅读内置算法、UF 源码或资产。这是 **Assembly 当前有限矩形地图**的契约，不是 MIRA 对任意游戏的寻路标准。

## 提供者接口

提供者是可实例化的 Godot 4 `RefCounted`，构造时不接收参数；场景同步调用：

```gdscript
func find_route(start: Vector2i, goal: Vector2i, bounds: Vector2i, blocked: Dictionary) -> Array[Vector2i]
```

- `bounds` 是地图宽、高，不是最后一格坐标。合法格满足 `0 <= x < bounds.x` 和 `0 <= y < bounds.y`。
- `start`、`goal` 是地图格，不是像素或区块坐标。`blocked` 是障碍格集合：只看 `Vector2i` 键是否存在，不看值。地图及障碍由调用方持有；提供者只读，不保留对当前输入的依赖。
- 按行走顺序返回最短的等代价路径：**不含起点，包含终点**。每步只沿上下左右进入地图内非障碍格，不允许斜走、跳格、穿墙。等长路径不要求各实现选择同一方向。
- 起点或终点非法、被阻挡、终点不可达，或起终点相同，统一返回空数组。不写存档，不执行移动；实际下令、推进和显示仍由 Assembly 管理。

## 不看实现也能验

用 `bounds=(3,2)`、起点 `(0,0)`、终点 `(2,0)`，仅阻挡 `(1,0)`：唯一最短结果是 `[(0,1),(1,1),(2,1),(2,0)]`。再把终点移到 `(-1,0)`、移到障碍本身、设为起点，或额外堵住 `(1,1)`，结果都应为空。

已有的 [第一方开发者示例与 CLI 校验命令](../examples/assembly-reviewed-route/README.md) 从正常地图和默认组合出发，只将 `routes` 换成示例 ID，再验证上述契约和真实单位下令、移动、到达。[Windows Godot CLI 证据](https://github.com/Love-DC/CI/actions/runs/50220169902/job/154885518043) 确认示例走了 26 个合法格步；这是 headless 场景验证，不是安装器或鼠标实机验收。

## 对照两份随项目提供的实现

不运行游戏或修改组合，就能用一条 Godot 命令检查合同里容易遗漏的几个条件：

```powershell
godot --headless --path experiments/assembly --script res://tools/route_contract_audit.gd
```

检查器只加载仓库里固定的 Godot A* 与 GridSearch 适配器。它核对值为 `false` 或 `null` 的障碍键仍阻挡、调用前后障碍字典不变，并允许上下两条等长绕路。输出带提供者 ID 与失败条件；内置反例证明会拒绝把 `false` 当空地或改写字典的实现。它不接受额外脚本、路径或提供者参数，不评估性能或实际游戏体验。探针 helper 可由开发者在已审的本地副本里复用。

**可信边界：**先审核自己写的脚本，仅将它显式注册到隔离的本地 Assembly 副本；登记的 capability 为 `routes.cardinal`、contract 为 `1`。组合 JSON 只选择本地已注册 ID，不提供脚本路径，不会通过普通 MOD／分享包而注册或执行代码。默认发行表不变。
