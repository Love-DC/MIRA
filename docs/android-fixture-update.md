# Android 离线测试：首次安装、系统更新、数据保留

这是 **独立测试应用** Platform Check 的更新验收。Android 负责确认和安装，Frontier Hub 能启动同批签名的测试应用，但本次未实现从启动器下载或安装 APK。不需要 ADB 或 Root。

## 构建和交接

用已校验的 JDK 17、Android SDK Platform 35 和 Build Tools 35.0.0。在全新的本地输出目录运行 `packaging/android/build-preview.sh`（变量：`JAVA_HOME`、`ANDROID_JAR`、`ANDROID_BUILD_TOOLS`、`OUTPUT_DIR`）。同一次构建产生：

| 文件 | 应用标识 | versionCode |
|---|---|---:|
| `frontier-hub-app-preview-debug.apk` | `org.frontierhub.launcher.preview` | 1 |
| `frontier-hub-fixture-preview-debug.apk`（A）| `org.frontierhub.fixture` | 1 |
| `frontier-hub-fixture-update-preview-debug.apk`（B）| `org.frontierhub.fixture` | 2 |

交接这个完整批次和对应 `SHA256SUMS`。复制前校验三包 SHA-256，并对照来自同批构建证据的证书摘要（`apksigner verify --verbose --print-certs <apk>`）；A、B 和启动器三者必须一致。每次构建都使用新的临时签名并销毁私钥。同名旧包不能混用，勿用于正式发行。系统更新依赖应用标识、签名和版本匹配：[Android 更新规则](https://developer.android.com/google/play/app-updates)。

## WorkBuddy 真机步骤

1. 使用独立测试手机或测试用户空间，Android 8.0 或以上。不要修改 Unbroken Frontier 或它的数据；若测试包名已被上一批占用，改用空白测试空间，不通过卸载或清数据强行完成更新。用受信的本机文件管理器打开已验证哈希的 APK，由 Android 安装器确认。若设备策略拦截，记录提示并停止，不关闭系统安全检查。
2. 先安装启动器，确认能打开但不能启动尚未安装的 Platform Check。再安装 A；返回 Frontier Hub，选择 Platform Check 并启动，看到「版本 0.1-preview (1)」。
3. 点击「写入本地测试标记」，记录生成的值和截图。正常退出测试应用，重新从启动器打开，确认显示同一标记。
4. 打开 B 的 APK，确保系统显示是更新已有应用并选择取消。再从启动器打开 A，确认版本仍为 1、标记不变。再次打开 B 并确认系统更新。更新成功后从启动器打开应用，确认「版本 0.2-preview (2)」且标记完全一致。不能用先卸载后安装替代。
5. 报告设备型号、Android 版本、同批 APK 校验结果、系统安装/取消/更新提示，以及 A 和 B 各自版本与同一标记截图。若测试通过，最后可只卸载测试应用，确认平台仍可打开且 fixture 入口不可用。测试文件仅删除本人复制的三份 APK。

## 已验证的构建证据

Android SDK 35 + JDK 17.0.21.1 云端直编；三个 APK 通过 v2/v3 验签，均未申请 Android 权限，三份 SHA-256 均通过复核。A/B 的 DEX 字节一致，只验证版本覆盖，不引入程序行为变化。该测试批次签名 SHA-256：

`a80c8478e5d9780fb941ee02343dc0e4db9f83356c455ac74eac275aea2a5784`

```
276001dab6c3f87623063d2a2f8b3965b251c3d5c7d0d08ab8df5efeb0a902a8  frontier-hub-app-preview-debug.apk
0fcb23e4907819ecc1d1e81b561e025b17d7b9bc0206b2a4d8ac8f61ba2ef8cf  frontier-hub-fixture-preview-debug.apk
58c21de50ba0def0ee6e6e344223f08245e719864c095ad2a2c721de1e5d4fd5  frontier-hub-fixture-update-preview-debug.apk
```

未在模拟器或设备执行。尚不能声称系统安装、覆盖升级或应用数据跨版本保留已通过。
