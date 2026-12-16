# Android 预览构建记录

用经校验的 Android SDK Platform 35、Build Tools 35.0.0、Azul JDK 17 执行 `packaging/android/build-preview.sh`，生成启动器与独立测试应用两个 APK。通过 `apksigner` 的 APK v2/v3 签名验证；通过 aapt2 检查活动入口、最低 API 26/目标 API 35。APK 纯 DEX，不包含原生 ABI 库。平台仅精确查询第二个测试应用，没有安装、网络或全应用查询权限。

- 启动器：`org.frontierhub.launcher.preview`，SHA-256 `bf2c548620c59abf5f93e4604948c4961337052bb8340befa25d144fa090cc50`。
- 仅用于第二应用接入测试：`org.frontierhub.fixture`，SHA-256 `c0139b8857141cfd45da0b60071f362972c23e089c3c760802b5c1b128453773`。

这两个包使用临时测试证书，不能续升正式版本。没有触碰 Unbroken Frontier 的包名、安装、存档或签名。尚未启动物理 Android 设备，也未验证启动器点开 Fixture 的真机行为。Windows 安装器未生成。

真机接续见 [WorkBuddy 任务](workbuddy.md)。不要对已装的游戏执行覆盖或清理。
