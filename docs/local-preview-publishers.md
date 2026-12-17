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
python -m tools.build_preview_feed my-input my-feed
```

两个输出目录都必须尚不存在，父目录必须已存在。第一条命令复制原 ZIP，
生成标准目录和发行清单；不解压、不执行、不检查可执行文件的架构或
Authenticode 签名。第二条为本地预览签发独立、短时有效的 TUF 元数据。
两条命令都不上传文件，也不会让制品获得安装许可。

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
