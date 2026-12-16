# Android 内置测试应用：由正常系统安装器确认

此实验仅构建在显式设置 `ENABLE_DEMO_INSTALLER=1` 的 SDK 脚本第四份 APK 中。默认平台仍无安装权限。实验独立包名为 `org.frontierhub.launcher.installpreview`，Android 9+ 显示安装入口；没有下载、第三方 APK、降级、卸载、后台静默安装或 UF 接口。

- 每批次使用临时同签名的 fixture A/B。安装按钮只读编译内置的两份 APK及其 SHA-256，不接收 URI、用户路径或目录自定义 APK；候选包还需在系统解析后与平台当前单一签名、固定包名、候选版本和已安装状态一致。
- `REQUEST_INSTALL_PACKAGES` 仅此实验包声明；未允许时只打开 Android 此来源的系统设置。用户返回后再次主动点击才会交给 Android 的系统安装程序，拒绝或者取消照常生效。只发给 Android 解析出的系统组件，非导出的只读提供者仅授予单个固定 APK URI。
- 使用 [Android ACTION_INSTALL_PACKAGE](https://developer.android.com/reference/android/content/Intent#ACTION_INSTALL_PACKAGE)（已弃用但仍存在于 AOSP；后续移至 PackageInstaller 会话）。系统安装成功不靠 Intent 返回猜测，返回界面读取已安装版本。两个定长缓存文件为该应用私有，由 Android 清理且不触及下载目录或存档。

## WorkBuddy 验收

1. 用 Android 9+ 的独立测试设备或测试用户。验证同批四份 APK 哈希。不安装旧预览 A/B，不使用实际游戏 APK，不清数据、不关闭设备安全检查。
2. 只通过 Android 安装实验平台 APK，打开 Platform Check，点「安装内置测试应用 A」。拒绝授予安装来源权限时应不能安装。经测试者主动许可此测试来源后返回并重新点击。先取消，确认没有测试应用；再点击确认，确认 A 版本。
3. 打开 A，写入测试标记并重开确认。回到平台点「将测试应用升级到 B」。先取消，确认 A 版本与标记不变；再确认更新，打开 B 核对同一个标记。B 不应再显示安装或升级按钮。
4. 返回平台后撤销这个实验包的安装来源授权。记录设备/系统、APK 哈希、安装/拒绝/取消/更新证据。若无系统组件或受管理设备禁止安装，只记录限制，不改系统策略。不要把编译通过当手机验收。
