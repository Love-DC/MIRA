# Frontier Hub · 独立游戏平台预览

Frontier Hub 的代码、应用目录和安装边界与游戏分离。不需要 Godot 或任何游戏即可打开。Unbroken Frontier 是第一个真实项目接入，当前只接入目录展示；第二个 Android Fixture 是此仓独立应用。两个预览条目都不是已公开发行的游戏包。

## 当前可以实际验证

- 空应用库。桌面使用 Tk（Linux 已验证系统 Tk 8.6），不读任何游戏文件。
- 两个目录条目及通用未知应用条目。桌面查看详情，但**未接可信源前默认禁用安装和启动**。
- python-tuf 校验目录、应用发行清单及制品三份目标；使用测试私钥在内存真实签名，自测包括篡改、过期、回放和错误签名。下载后的制品只进入临时区，不会解包或启动。
- MOD 预检：按精确版本、依赖、冲突和摘要生成确定性的启用顺序。只处理声明，不执行第三方代码、不写存档。
- Android 项目无网络和安装权限，零游戏也可开。仅对内置测试包绑定 Android 系统 launcher intent；游戏正式包身份未绑定。两个 Android 预览 APK 已离线编译签名，待真机打开；Windows 安装器尚未产出。

## 本地运行

```text
python -m desktop.app
python -m desktop.app --catalog fixtures/preview
python -m platform_core.catalog fixtures
python -m mods.profile fixtures/mods
python -m pip install -r requirements-release.txt
python -m unittest discover -s tests -v
```

无显示设备可在桌面命令后加 `--headless`。Linux 用系统 Python/Tk，若某运行时的 Tk 9 找不到字体，请用系统 Tk 8.6。预览目录没有假装存在游戏包，因此不要把 `fixtures/preview` 当完整发行源交给离线完整性工具。

## 两端的构建及试装

[Windows / Android 验收任务](docs/workbuddy.md) · [共享协议](docs/protocol.md) · [已有成果复用](docs/integration.md)

GitHub Actions `Launcher previews (not published)` 生成独立测试制品，不上传发行频道，也不要求正式密钥。未实际运行成功之前，不将其描述为可安装版本。
