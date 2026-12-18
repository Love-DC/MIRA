# 核对收到的 MOD 预设

如果你收到了 `preset.json`，在安装或导入任何 MOD 之前可以运行：

```shell
python -m mods.library_profiles --review "我的本地 MOD 库" "收到的作品/preset.json"
```

- `missing` 非空：向提供者索取列表中的 MOD ID、版本和清单 SHA-256。即使库目录还没建立，这个检查也不会替你建立。
- `missing` 为空并返回 `plan`：这些本地清单及其依赖通过检查，`ordered` 是依赖顺序。这不代表具体游戏支持该预设。
- 非零退出：预设、已有记录或依赖无效。检查错误信息，不要改指纹来绕过验证。

本命令不会导入、启用、启动或上传任何文件；不加 `--review` 则保留原本只生成有效预览计划的行为。
