# Assembly Field：第二位作者更换中继目的地的验证

这是独立源码夹具，不是发布版中的关卡编辑器。正式双闸水道仍用原有中继点，默认山脊没有中继目标；现有 JSON 不接受目的地或脚本字段。

夹具中的作者把 3×3 目标区平移到 `Rect2i(24, 18, 3, 3)`，中心为 (25,19)，与官方区域不重叠。它先用现有地形接口检查全部格子可行，再把坐标平移给已有中继占位规则。同格的两个侦察员仍只能算一个；阻挡区和越界区被拒。真实场景里分别给两名侦察员发送移动指令，新区域 0/2 → 1/2 → 2/2，官方区域仍为 0/2。

从源码仓库根目录复现，把输出路径换成尚不存在的本地绝对 JSON：

```sh
python experiments/assembly/tools/compose_demo.py derive --terrain canal_crossings --routes external --fog shadow_fog --output /tmp/mira-author-relay.json
godot --headless --path experiments/assembly --script res://author_relay_destination_test.gd -- --composition /tmp/mira-author-relay.json
godot --headless --path experiments/assembly --script res://author_relay_destination_test.gd
```

这条样例验证了用同样的规则、地形、寻路和迷雾在独立源码中换目的地的可行性。若以后开放创作者的目标选择，最小复用点是把规则的目标区域从常量提取为受校验的输入；此轮不新增协议、运行时功能、存档字段或外部脚本入口。
