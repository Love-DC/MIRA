# MIRA Windows 预览：安装、试玩与反馈

这是 **Windows x64 启动器预览**，不是正式签名发行。它能离线安装和管理自带的
Platform Check A/B 测试应用；**不能安装 Unbroken Frontier**。不用另装
Python、Go、Godot 或游戏。

## 下载一份预览包

- [下载 MIRA Windows 预览 ZIP](https://github.com/Love-DC/MIRA/actions/runs/50568225016/artifacts/17341768148)。
  下载页的 ZIP 和解压后的安装器仍沿用 **FrontierHub** 旧名；安装完请在 Windows
  开始菜单搜索 **MIRA Preview**。不需要另外下载测试应用 ZIP。
- 如 GitHub 要求登录，登录后从上述链接下载，或到[同一构建页面](https://github.com/Love-DC/MIRA/actions/runs/50568225016)
  的 Artifacts 选择 `frontier-hub-windows-preview-test-only`。
  此未签名测试包来自成功的主线提交 [`75bf0fdb`](https://github.com/Love-DC/MIRA/commit/75bf0fdb94198914e2eddad56d6ce35022629ef2)，
  GitHub 标记到期时间为 2027-03-20 02:03 UTC。过期时去
  [Windows 预览构建页](https://github.com/Love-DC/MIRA/actions/workflows/preview.yml)
  选最近一次 **main 成功构建**中的同名产物；不要从镜像下载未知文件。
- 如要核对这个 ZIP，右键所在文件夹选择「在终端中打开」，执行
  `Get-FileHash -Algorithm SHA256 -LiteralPath '你下载的 ZIP 文件名.zip'`。
  此批 ZIP 的 SHA-256 是
  `324a822ebd810282c21cc066a8076e455ca29d319e19df4a1f2511f56de4af0d`。
  这不是解压后 EXE 的摘要，也不能替代 Windows 的安全判断。
- 历史留档：[旧版 ZIP](https://github.com/Love-DC/MIRA/actions/runs/49959915403/artifacts/17073262216)
  （提交 `a8c08bb0`，2027-03-17 02:30 UTC 到期）。

## 手动走一遍（约 5 分钟）

1. 解压 ZIP，打开 `FrontierHub-Preview-Windows-x64.exe`。安装向导和开始菜单显示
   **MIRA Preview**，EXE 沿用旧文件名。安装向导可选「简体中文」或 English；首次按 Windows 界面语言推荐。按默认路径安装即可；不要指向现有游戏目录。初次安装默认不创建桌面快捷方式，需要时在向导中勾选创建桌面快捷方式。不勾选也能从开始菜单打开。
   如果 Windows 或组织策略拦截这个未签名预览，请停止并记录原文，不要关闭防护或绕过限制。
2. 从开始菜单打开 **MIRA Preview**，选 **Platform Check（仅测试）**。在下方点
   「安装 / 切换 A」，看到「当前：A」后再点「启动已安装版本」。应弹出
   `Platform Check 0.1.0`，关掉弹窗回 MIRA。
3. 点「安装 / 切换 B」，再启动，确认弹窗是 `Platform Check 0.2.0`。
   点「回退上个版本」，确认当前回到 A；重开 MIRA 后仍应显示 A。
4. 点「卸载测试应用」并确认。当前应显示「未安装」，启动和回退变灰；MIRA 与其他
   游戏不受影响。若希望卸载 MIRA 本身，请在 Windows 设置的「已安装的应用」中
   找 **MIRA Preview**，不要手动删除存档目录。
5. 可选：窗口缩小后用 Tab 从应用列表进入详情，Page Down 翻页，再按 Tab 到测试按钮。
   如果看不到面板，选中 Platform Check 并读详情里的制品校验提示；保留这条提示再反馈。

## 哪些已验证

[本批 Windows runner](https://github.com/Love-DC/MIRA/actions/runs/50568225016/job/156034062822)
通过了隔离状态下的 Platform Check A/B/A 测试，以及另行运行的打包启动器安装、启动和卸载检查。
这两项不是普通玩家在同一安装器里完整走完第 1–4 步的证明。

[原生 Windows runner](https://github.com/Love-DC/MIRA/actions/runs/49959915403/job/153992613061)
实际安装、启动和重装 MIRA，验过内置 A/B，并核对重装前后测试标记的 SHA-256 不变。
它也确认未签名预览会被平台的签名校验门禁拒绝。**这些不能代替普通 Windows 桌面的
手动验收。** 若失败，反馈构建号、Windows 版本、显示缩放、停在哪一步，以及界面
原文或截图；不需要附真实游戏存档。


**诊断**：从开始菜单打开「MIRA Preview」或双击 `FrontierHub.exe` 进入界面。
需查看 JSON 安装状态时，在终端中运行同一安装目录下的 `FrontierHub-CLI.exe --fixture-status`；
诊断程序保留终端输出，不是日常入口。


## 可选创作预览

常规安装器不包含创作器。选择 Actions 的 `with_creator` 构建选项才会打出
`mira-windows-with-creator-test-only`。安装向导显示 **MIRA Preview with Creator**，默认安装路径与常规预览分开。此预览把同一提交中的创作器和
Assembly Field 播放器放入同一安装器，不额外下载游戏、不会让任何游戏条目可安装，
也不接入 UF。安装后，在应用库顶部的「先试玩」卡片点击「打开创作器」；进去可以直接点「先试玩示例」，也可另存一份本地组合，
再单独点击「试玩已保存组合」。关闭试玩窗口不会退出 MIRA。
缺少随安装器提供的创作器时，没有该入口。文件改动后，入口拒绝启动并提示重装，
不能通过指定另一个 EXE 绕过。该安装器仍是未签名预览；不要绕过 Windows 提示。
