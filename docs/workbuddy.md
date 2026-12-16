# WorkBuddy：独立平台预览，不修改 Unbroken Frontier 本体

以交接文件内的 SOURCE-COMMIT.txt 或独立平台仓的精确提交为输入；Git bundle 可离线克隆。使用独立测试账户、配置及目录。不可使用用户正在游玩的 UF 存档来验证；不替换、覆盖或卸载任何现有 UF APK/程序。提交日志和所测制品的完整 SHA-256。

## Windows 11 x64

1. Python 3.12 x64、PyInstaller 6.12.0、Inno Setup 6。执行 `.github/workflows/preview.yml` 中 Windows 构建步骤。产出 `FrontierHub-Preview-Windows-x64.exe` 只供测试，未签署，不对外发放。
2. 在隔离账户确认 Windows 系统对预览安装器的正常处置。安装平台，打开默认两个条目，逐条点详情并确认安装/启动禁用。使用指定空目录再打开，显示空库并正常退出。不需要装任何游戏。
3. 卸载平台，确认没有读写用户现有游戏目录。保留安装器、日志、版本和截图。不是游戏 Windows 发行任务。
4. 测试应用 Windows A/B 是独立 PE，不是平台安装器。在同一隔离环境按 [A/B 步骤](windows-fixture.md) 启动并核对原标记，不能把手动回退测试应用等同于平台内回滚。

## Android ARM64

1. [AGP 8.9.0](https://developer.android.com/build/releases/agp-8-9-0-release-notes)、Gradle 8.11.1、JDK 17、SDK/Build Tools 35。在 `android-launcher` 可先用随附的同批签名 APK。复现编译优先执行预览工作流或 `packaging/android/build-preview.sh`；Gradle 工程作为另一路，若仓源可用可运行 `gradle --no-daemon :app:assembleDebug :fixture:assembleDebug`。
2. 物理手机通过正常系统安装界面先仅装平台。离线打开，显示 UF 发行身份未绑定、测试应用未安装；没有后台下载或安装权限。再单独装 Fixture APK，返回平台，点打开到真实测试应用页面，回来并卸载测试应用，平台仍正常。玩家流程不依赖 Root、ADB。
3. 再用 `-PcatalogRoot=<绝对路径>/fixtures` 生成真正空目录预览；平台仍正常启动。若操作系统拒绝安装或缺环境，保留错误证据，不能记录成通过。
4. 检查 APK 清单没有网络/申请安装/全应用查询等宽权限；仅精确查询测试应用。只给 debug 测试身份，切勿拿正式游戏 APK 来覆盖验证。

使用三包批次时，按 [Android 真机 A/B](android-fixture-update.md) 验证系统取消、有效覆盖更新和测试数据保留。如果旧预览批次已装，不要强盖或清数据，换新测试空间。绝不删除 Unbroken Frontier。

新版四包交接优先执行[启动器内的系统安装实验](android-installer-preview.md)。它与默认无安装权限的版本独立，同批 APK 不混用。
