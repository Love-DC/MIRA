# 无官方账号的独立本地发行源预览

从 MIRA 仓库根目录，在已安装 `requirements-release.txt` 的 Python 环境运行：

```sh
python -m unittest discover -s tests -p test_two_local_publishers.py -v
```

这条验收在两个临时目录内各建一份数据类 ZIP 测试条目，调用
`tools.build_preview_feed` 生成不同的临时 TUF 根，再通过两个仅绑定
`127.0.0.1` 的 HTTPS 端口浏览。第一个源只列出 `platform-check`，第二个
只列出 `community-check`。MIRA 实际只请求经过校验的目录，不下载制品，
两条目都不允许安装或启动。把第一处的 TUF 根误用到第二个 HTTPS 源时，
目录请求会被拒绝。测试自动关闭服务并删除临时文件，不接触系统证书库、
MIRA 官方账号或服务器。

## 从一份 Windows x64 ZIP 开始

无需手写两个 JSON 文件或计算哈希。从 MIRA 仓库根目录运行：

```sh
python -m tools.stage_windows_release game.zip my-input --app-id independent-scout --channel preview --sequence 1 --version 0.1.0
python -m desktop.app --catalog my-input
```

游戏库会显示 `independent-scout`。这里只是浏览本地目录，不能安装或启动；
无需签名、TLS、账号或公网。没有桌面时，给第二条命令加 `--headless`，
会输出同一条目录记录的 JSON，不打开窗口。

第一条命令只复制 ZIP 并生成标准目录和发行清单，不解压、不运行，也不检查
程序架构或 Authenticode 签名。实际送审前，可以把自己的预期入口和所有边车列出来，
避免把 EXE 错放在额外的外层目录，或等到安装时才发现缺少 PCK 等数据：

```sh
python -m tools.stage_windows_release game.zip my-input --app-id independent-scout --channel preview --sequence 1 --version 0.1.0 --expect-entrypoint Scout.exe --expect-sidecar assets/Scout.pck --expect-sidecar readme.txt
```

如果只包含 EXE，可以仅传 `--expect-entrypoint`。路径是 ZIP 内使用 `/` 分隔的精确相对
路径，须列出所有其他文件。这个检查只读 ZIP 中央目录，用现有安装器的布局校验；不会解包、
运行、检查文件内容或签名，也不会授予安装许可。两项旗标不传时，仍是原来的只读目录浏览流程。

需要继续验证签名目录时，可以从相同目录生成短时有效、独立签名的本地 TUF 预览源：

```sh
python -m tools.build_preview_feed my-input my-feed
```

`my-input` 和 `my-feed` 都必须尚不存在、父目录已存在。这些命令不上传文件，
也不授予安装许可。

## 用自己的本地目录重复生成

先按[目录协议](protocol.md)准备两个文件树。每个输入目录含
`catalog.json`、其中声明的发行清单和数据类测试制品。目录布局的完整例子见
[验收中生成输入的代码](../tests/test_two_local_publishers.py)。

```sh
python -m tools.build_preview_feed /path/to/input-a /path/to/feed-a
python -m tools.build_preview_feed /path/to/input-b /path/to/feed-b
```

两个输出目录都必须尚不存在。每次生成的临时根都不同，不可混用。部署验证
使用彼此独立的 `metadata/` 与 `targets/`，在自己的 HTTPS 测试服务中各自托管；
不接受 HTTP，也不能用从尚未信任的源下载的根自动为同一个源授权。用另一条
已信任的本机路径传入对应的 TUF 根、保持缓存分别独立，并给该试运行的
客户端进程提供可验证的测试 TLS 证书链。

```sh
python -m desktop.app --headless --feed https://127.0.0.1:PORT --feed-root /trusted/copy/of/root.json --feed-cache /private/cache-for-this-feed
```

预览工具不保存签名私钥，生成的测试根和元数据约两天后失效。这不是面向
互联网的部署或生产发行教程；不是跨源合并、账户联邦、安装授权或服务联盟的验收。

## 独立审批方确认后的 Windows 源码测试入口

以下命令仅供发布者和测试方在 Windows 的 MIRA 源码检出中使用，不是
默认安装器功能。需要已经验证的 Windows 原生签名、按独立路径取得的 TUF 根、
[独立审批文件](protocol.md)及通过另一可信渠道获得的该文件 SHA-256。
预览源、制品、根和审批不能由同一下载链接互相授权。没有签名及独立批准时，
请留在上面的只读目录预览，不会安装或启动。

为该应用创建独立的私有版本仓及其空的 `blobs` 子目录，并另建私有 TUF 缓存。
路径必须是已经存在的绝对本机路径；确认 Windows ACL 只允许本测试账户使用。
在 MIRA 源码根目录（有 `requirements-release.txt` 的 Python 环境）运行：

```powershell
python -m tools.run_local_windows_preview --feed https://127.0.0.1:8443/ --feed-root C:/mira-test/trust/root.json --feed-cache C:/mira-test/tuf-cache --approval C:/mira-test/review/approval.json --approval-sha256 <审批文件的独立SHA-256> --version-store C:/mira-test/app-store --install-sequence 1
```

请换成你的测试 URL、绝对路径和实际摘要，不要直接保留尖括号占位符。
配置检查不联网、不改文件；打开窗口会按原流程读取签名目录。只有在列表选择
精确匹配独立批准的游戏，并点击「安装已批准版本」后才会请求并验证目标制品。
不会自动启动，也不为 Unbroken Frontier 或内置 Platform Check 开启新入口。

### 离线核对已送审的最终 Windows 文件

在上传私有候选或运行上述测试入口前，可先比较本地最终 ZIP、发行清单和已经
从独立渠道取得并固定摘要的审批文件。它不读取信任根、不联网、不解包、不运行制品；
通过只表示这些本地字节与审核输入一致，不表示证书/TUF 已验或准予安装。

```powershell
python -m tools.check_reviewed_windows_package --archive $finalZip --release $releaseJson --approval $reviewJson --approval-sha256 $independentReviewSha256 --sequence 1
```

三个文件均使用已有的本机绝对路径，序号明确选用本次审核的版本。独立批准与
它自己的可信摘要不可由候选 ZIP、库存列表或待验证的下载源生成。本检查不能启用 UF。
