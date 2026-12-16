# 应用目录 v1

`catalog.json`: `{"schema":1,"apps":[{"app_id":"my-game","channel":"preview","manifest":"releases/my-game/preview.json"}]}`。空数组有效；允许稳定/测试两个渠道，同一应用＋渠道唯一。展示名称不会授权安装或执行。

发行清单：`schema,app_id,channel,sequence,version,artifacts`。制品字段：`target,platform,arch,kind,size,sha256`。`target` 只能指向 `artifacts/<app_id>/<channel>/<sequence>/<file>`，没有 URL、脚本、执行命令或自带信任锚。版本字符串供显示；序号用于新版本判断，不能替代 Android 的 versionCode。Windows ZIP、Android APK 和 Linux tar.gz 按平台与架构组合校验。本协议 `schema:1` 刻意不承诺未知扩展字段兼容。

安装授权和目录展示分开。生产适配器将固定发布者的 HTTPS 源、独立提供的 TUF 根与持久信任缓存绑定；签名覆盖目录、发行清单和制品三层。间接指向的制品大小、SHA-256 与 TUF 签名目标也必须相同。Windows 还需要可信发布者的签名与已验证的安装目录入口；Android 需要校验包名、签名证书和 versionCode，交给系统安装界面。平台本轮没有通用 launch hooks，不激活未验制品。

MOD 为单独的内容目录和每世界 profile；平台检查显式启停、版本/依赖/冲突、摘要和顺序，游戏负责解释 MOD 数据、能力与存档绑定。预检永不改写旧存档。平台不会强制绑定某个世界、游戏或安装目录。

后续优先做 A→B→校验失败保留 A、再验证回滚与重启核对存档。Android 不因要求回滚而绕过系统的签名、确认或版本限制；正式方案必须在真实设备定义数据可兼容范围。
