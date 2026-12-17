# 应用目录 v1

`catalog.json`: `{"schema":1,"apps":[{"app_id":"my-game","channel":"preview","manifest":"releases/my-game/preview.json"}]}`。空数组有效；允许稳定/测试两个渠道，同一应用＋渠道唯一。展示名称不会授权安装或执行。

发行清单：`schema,app_id,channel,sequence,version,artifacts`。制品字段：`target,platform,arch,kind,size,sha256`。`target` 只能指向 `artifacts/<app_id>/<channel>/<sequence>/<file>`，没有 URL、脚本、执行命令或自带信任锚。版本字符串供显示；序号用于新版本判断，不能替代 Android 的 versionCode。Windows ZIP、Android APK 和 Linux tar.gz 按平台与架构组合校验。本协议 `schema:1` 刻意不承诺未知扩展字段兼容。

安装授权和目录展示分开。生产适配器将固定发布者的 HTTPS 源、独立提供的 TUF 根与持久信任缓存绑定；签名覆盖目录、发行清单和制品三层。间接指向的制品大小、SHA-256 与 TUF 签名目标也必须相同。Windows 还需要可信发布者的签名与已验证的安装目录入口；Android 需要校验包名、签名证书和 versionCode，交给系统安装界面。平台本轮没有通用 launch hooks，不激活未验制品。

MOD 为单独的内容目录和每世界 profile；平台检查显式启停、版本/依赖/冲突、摘要和顺序，游戏负责解释 MOD 数据、能力与存档绑定。预检永不改写旧存档。平台不会强制绑定某个世界、游戏或安装目录。

后续优先做 A→B→校验失败保留 A、再验证回滚与重启核对存档。Android 不因要求回滚而绕过系统的签名、确认或版本限制；正式方案必须在真实设备定义数据可兼容范围。

## 已验证的签名、切换与回退

测试走真实本机 TLS 服务器和 TUF 临时发行根；未受信测试证书、重定向或签名错误均被拒绝。生产传输只连接运行时独立配置的一处 HTTPS 源，不读目录中的 URL，不跟随重定向，也不关闭证书验证。Windows 的本地私有缓存 ACL 由客户端配置。

`VersionStore` 只接收通过 TUF 的临时制品，按摘要放进专用缓存；受信适配器验证与健康回调成功才替换活动指针。测试实际签了 A、B、失败的 C，验证 C 不改当前 B，再本地回滚至 A，最高序号仍是 B。测试不解包、不运行程序，也没有操作系统里的实际安装切换。该测试不是系统注册安装或原生启动健康确认；隔离安装树实验见下。版本仓序列化写入，不宣称跨平台断电持久性。

## 实验：独立 Windows 安装树（不启动）

`install_approved_windows_app` 只接受调用方独立批准的应用/渠道、序号、ZIP 摘要、Windows 发布者证书摘要、固定入口与辅助文件摘要。它复用 TUF 和安全 ZIP 暂存，将校验后完整目录放进该应用独立的私有版本仓，再切换活动记录；在记录发布失败时清理本次新安装树。不启动程序，不改变其他应用、玩家存档或旧版本目录。ZIP 与摘要验证、真实签名及失败保留覆盖隔离 Windows 测试夹具，不是正式游戏发行或启动健康验收。此 API 没有默认应用策略或 UI 路线，UF 仍不可安装。
