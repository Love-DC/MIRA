# Windows 测试应用：Platform Check

这是与 Unbroken Frontier 及平台代码无关的第二个测试应用。它没有网络、
依赖及默认写入行为：Windows 双击程序时显示带版本号的系统提示框，关闭即可退出。
只在测试命令显式传入一次性测试目录时，才写入或检查测试标记。

## 生成

需要 Go 1.22+ 和 Python 3；不下载第三方模块。

```text
python fixtures/windows-app/build.py --target windows --output out/platform-check
```

结果是 A（0.1.0）和 B（0.2.0）两个 Windows AMD64 测试版本。各有独立的
`platform-check.exe` 及只包含该程序的 `platform-check.zip`，便于接入测试版
发行清单与签名测试源。可执行文件本身没有 Authenticode 签名，不用作正式发行。

## 实跑

在 Windows 上从发行测试流程选 A，或用解出的 A 运行：

1. 双击 A，确认系统弹窗标题为 `Platform Check 0.1.0`。应用不依赖平台也能启动。
2. 在 PowerShell 把 `$state` 设为已存在的**绝对路径**一次性测试目录，不得使用
   任何游戏存档或配置目录。执行 `& $exeA --test-state write $state`，必须返回 0。
3. 更新到 B，双击确认弹窗标题改变为 `Platform Check 0.2.0`；执行
   `& $exeB --test-state read $state`，必须返回 0。
4. 回退 A，再次查看标题并执行 `& $exeA --test-state read $state`。
   卸载夹具只移除制品目录，测试标记应仍在。只清理由本次测试创建的目录。

要用 Linux 验证同一源码的 CLI，把构建参数 `--target windows` 改成
`--target linux`；生成无扩展名的 ELF。Linux 的 CLI 成功与 Windows PE
构建成功不等同于 Windows 运行已验收。

单独执行构建与验证测试时，将 `FRONTIER_FIXTURE_GO` 设为 Go 编译器绝对路径，
然后运行 `python -m unittest discover -s tests -p test_windows_fixture.py -v`。


可用 `python -m desktop.app --platform-check-dir 已解包目录` 显示 A/B 测试入口，
目录内放置 `A/platform-check.exe` 与 `B/platform-check.exe`（Linux 无 .exe）。
入口只启动集成时固定 SHA-256 的原版测试制品；自行重新编译的未知制品不会自动受信。

在 MIRA 的测试面板中，先点「安装 / 切换 A」，再点「启动已安装版本」。
然后安装 B 并启动，最后用「回退上个版本」切回 A。导入仅接受固定摘要，
版本存放在当前账户的 MIRA 专用目录，测试面板不读取或修改任何游戏数据。

最后点击「卸载测试应用」并确认。版本会从 MIRA 中移除，启动和回退入口会停用；
测试存档会保留，且不影响 MIRA 自身或其他游戏。

Windows CI 的 MIRA Preview 安装包自带 A、B 两个 Platform Check 测试版本。正常从开始菜单打开 MIRA，测试面板会显示「安装 / 切换 A」和「安装 / 切换 B」；安装后必须另点「启动已安装版本」才会运行。不需要 Python、命令行或网络。内置制品校验不通过时不显示此面板。它不是正式游戏发布源，不会下载或安装 Unbroken Frontier。
