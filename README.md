# MIRA · 独立游戏平台预览

MIRA 的代码、应用目录和安装边界与游戏分离。不需要 Godot 或任何游戏即可打开。Unbroken Frontier 是拟接入的首个正式游戏，目前只在目录中展示；另有分别在 Windows 与 Android 上构建的独立测试应用 Platform Check。两个预览条目都不是已公开发行的游戏包。

## 当前可以实际验证

- 空应用库。桌面使用 Tk（Linux 已验证系统 Tk 8.6），不读任何游戏文件。
- 两个目录条目及通用未知应用条目。桌面查看详情，但**未接可信源前默认禁用安装和启动**。
- 独立发行源可在同一临时信任根下生成连续版本。真实 HTTPS 和 TUF 验证目录、发行清单、制品；桌面测试可在私有候选目录解包、切换或回退已验证制品，不从平台界面安装或执行。
- MOD 预检按精确版本、依赖、冲突和摘要生成启用顺序。[创作者工具](docs/creator-quickstart.md)能生成模板、验证清单并打成可复现的仅数据 ZIP；不执行第三方代码、不写存档。
- Android 项目无网络和安装权限，零游戏也可开。仅对内置测试包绑定 Android 系统 launcher intent；游戏正式包身份未绑定。同签名的 Android 平台和测试应用 A/B 三个 APK 已离线编译并验签，另有显式启用的[离线系统安装实验 APK](docs/android-installer-preview.md)，仅安装内置测试应用，待真机确认。Windows 测试应用已交叉编译，平台安装器尚未产出。

## 本地运行

```text
python -m desktop.app
python -m desktop.app --catalog fixtures/preview
python -m platform_core.catalog fixtures
python -m mods.profile fixtures/mods
python -m pip install -r requirements-release.txt
python -m unittest discover -s tests -v
```

无显示设备可在桌面命令后加 `--headless`。

- 已获独立信任根和私有缓存时，用 `python -m desktop.app --feed HTTPS地址 --feed-root 根文件 --feed-cache 私有缓存目录` 浏览签名目录。信任或连接失败不会打开原离线列表，成功也只浏览，不下载制品。
- 用 `python -m desktop.app --mod-import-root 私有目录` 显示「导入 MOD」。请选择由创作者工具打出的 ZIP。导入只进入私有预览库，不启用、不写游戏；也可运行 `python -m mods.import_package 包.zip 私有库目录`。
- `python -m tools.version_status 版本仓目录 应用ID 渠道` 校验当前缓存制品。通过不代表操作系统已安装。

Linux 用系统 Python/Tk，若某运行时的 Tk 9 找不到字体，请用系统 Tk 8.6。预览目录没有假装存在游戏包，因此不要把 `fixtures/preview` 当完整发行源交给离线完整性工具。

## 两端的构建及试装

[Windows / Android 验收任务](docs/workbuddy.md) · [Android A/B](docs/android-fixture-update.md) · [Windows 测试应用](docs/windows-fixture.md) · [共享协议](docs/protocol.md) · [架构与边界](docs/mira-architecture.md)

GitHub Actions `Launcher previews (not published)` 生成独立测试制品，不上传发行频道，也不要求正式密钥。未实际运行成功之前，不将其描述为可安装版本。

## 项目入口

- [架构与信任边界](docs/mira-architecture.md)
- [开发与验证规范](CONTRIBUTING.md)
- [GitHub Issues](https://github.com/Love-DC/MIRA/issues) · [GitHub Actions](https://github.com/Love-DC/MIRA/actions)

下一批验证目标：Windows 原生试装和启动 → Android 真机安装、取消和覆盖升级 → Unbroken Frontier 游戏接入 → MOD 下载、启停、配置及游戏实际加载 → 创作者发布闭环。MIRA 是早期预览的正式项目名；现有测试包标识不因文档改名而变化。
