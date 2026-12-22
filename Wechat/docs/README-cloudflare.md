# ipas：Cloudflare IPA 内部分发

安装页：<https://ipas.bearone179.workers.dev>

2026-12-03 已上线 App Vault V2（含参考图球体与轻微转动）。首页为应用中心；当前应用详情为 <https://ipas.bearone179.workers.dev/apps/wechat-pro>，历史版本为 `/apps/wechat-pro/history`，原 `/releases/:id` 分享入口继续使用。线上沿用真实版本密码，本地预览密码不用于线上。

一个 Worker、私有 `ios-builds` R2 桶。保留原有 `scripts/release_pgy.py`、`scripts/pgy_feishu.py` 和 `scripts/resign_ipa.py`，原蒲公英入口仍可独立使用。

## 当前多应用支持情况

当前实现是单应用（微信多开）、多历史版本，不是多应用管理平台。R2 catalog、推荐版本、保留策略与发布校验仍按微信应用组织。`ipas` 是统一平台入口名称；接入其他应用前，需要增加 `app_id` 及应用独立的目录、推荐版本与保留策略，不能直接把其他应用当成微信历史版本上传。

## 日常发布

以下命令在项目根目录执行：

```sh
cd /Users/bear/Desktop/HookApps/Wechat

# 重签默认 8.0.81 渠道 IPA，然后分片上传、设为推荐版本、发送飞书卡片
.venv/bin/python scripts/release_cf.py publish --desc '本次更新说明'

# 自选原始 IPA / Ad Hoc 描述文件
.venv/bin/python scripts/release_cf.py publish --ipa '/absolute/path/input.ipa' --profile '/absolute/path/profile.mobileprovision' --desc '更新说明'

# 复用已经签好的可信 IPA，不重新签名
.venv/bin/python scripts/release_cf.py publish --signed-ipa '/absolute/path/signed.ipa' --desc '更新说明'

# 失败后恢复：使用当次命令打印的 release.json 路径
.venv/bin/python scripts/release_cf.py resume '/absolute/path/release.json'
```

`--no-current` 发布为历史版本；`--skip-notify` 暂不发送飞书通知，后续 `resume` 可以补发。发布记录和 IPA 副本位于 `.releases/<release-id>/`，该目录不提交 Git。恢复命令会复核本地 IPA 的 SHA-256，查询 R2 的真实分片状态，再补传缺失分片。修改过的源文件不能继续同一上传。

首次 Cloudflare 发布复用了蒲公英流程已经生成的 Ad Hoc IPA。默认发布使用 `inputs/profiles/WeChatPro_AdHoc.mobileprovision` 重签，安装范围以包内描述文件的设备列表为准。要覆盖团队全部已注册且启用的 iPhone，请在 Apple Developer 为当前 Bundle ID 生成包含这些设备的 Ad Hoc 描述文件，并用新描述文件重签和发布。设备列表变动后也需要更新描述文件并重发。

## 安装密码

每个发布版本独立生成 6 位随机数字密码，并直接显示在飞书卡片中。没有额外复制按钮或代码块，使用飞书消息自带复制功能即可。密码不打印到日志或 README。

```sh
# 复制指定版本密码到剪贴板
.venv/bin/python scripts/release_cf.py password RELEASE_ID --copy

# 随机重置指定版本密码，并发送新卡片
.venv/bin/python scripts/release_cf.py password RELEASE_ID --reset
.venv/bin/python scripts/release_cf.py notify RELEASE_ID

# 为旧版本分配独立密码，不修改已有一致的密码
.venv/bin/python scripts/release_cf.py migrate-passwords
```

密码重置只影响指定版本，旧密码及后续使用旧签名链接的请求立即失效。已经开始的下载流不主动中断。全局安装密码及其旧修改命令已停用。

完整操作文档已整理到 [docs/版本管理](版本管理/README.md)，包含发布、恢复、通知、下架、回滚、删除、保留策略和密码管理。

## 版本管理

```sh
.venv/bin/python scripts/release_cf.py list
.venv/bin/python scripts/release_cf.py rollback RELEASE_ID
.venv/bin/python scripts/release_cf.py promote RELEASE_ID
.venv/bin/python scripts/release_cf.py withdraw RELEASE_ID
.venv/bin/python scripts/release_cf.py delete RELEASE_ID
.venv/bin/python scripts/release_cf.py prune --dry-run
.venv/bin/python scripts/release_cf.py prune
.venv/bin/python scripts/release_cf.py cleanup
```

- `rollback` 与 `promote` 都是切换安装页的推荐版本，不会自动修改设备已安装的应用。
- 当前推荐版本不能下架、删除或被保留策略清理。先切换到另一版本，再下架旧版本。
- 默认保留最近 **5 个历史版本，加上当前推荐版本**。按照发布时间排序，已下架但未清理的记录也占一个历史保留名额。
- 每次发布后执行保留策略。超出的版本不再显示和签发新链接，已签发下载凭证有最多两小时的过渡期。
- 删除及自动归档使用 2 小时 15 分钟的物理删除延迟；Worker 每小时第 15 分钟清理到期 IPA，每次最多 10 个。手动 `cleanup` 也只清理已经到期的对象。
- 单独 `withdraw` 保留 IPA，立即禁用下载；`delete` 同时安排延迟删除。它们均不能重新发布同一不可变 ID。
- R2 保留不可变 `metadata.json`；热目录最多保留最近 100 条已清理记录。`catalog.json` 是版本状态与当前推荐版本的唯一权威入口。

## 配置与部署

```sh
# 仅首次初始化；已有配置不会覆盖
.venv/bin/python scripts/cloudflare_admin.py init

# 使用已有 Wrangler OAuth 自动配置私有桶及 Worker 配置
.venv/bin/python scripts/cloudflare_admin.py configure

# 语法与部署安全检查，不运行应用构建或端到端测试
.venv/bin/python scripts/cloudflare_admin.py check

# 安全检查通过后部署并同步 Secret
.venv/bin/python scripts/cloudflare_admin.py deploy
```

私有配置统一保存在 `.secrets/cloudflare.json`，目录权限 700，文件权限 600。包含 R2 S3 凭据、管理令牌、URL 签名密钥、密码校验密钥、飞书配置；原 `.secrets/cloudflare配置.md` 的敏感内容已迁移。旧蒲公英环境文件未修改。

Worker 只接收三个 Secret：`PASSWORD_PEPPER`、`ADMIN_TOKEN`、`URL_SIGNING_KEY`；R2 使用 binding，不将 S3 凭据或飞书 webhook 上传到 Worker。`.gitignore` 排除私有配置、发布记录、IPA、描述文件及工具缓存。每版本明文密码单独保存于 `.secrets/release-passwords.json`（权限 600）。目录当前没有 Git 仓库；未来初始化后仍需保留这些忽略规则，不使用 `git add -f` 提交秘密文件。

Wrangler 固定为 4.170.0，优先使用项目本地安装，未安装时复用本机 npm 缓存中的同版本。需要在其他机器准备环境时：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r scripts/requirements-cloudflare.lock.txt
npm --prefix worker ci
```

部署命令会进行 Cloudflare 上传所需的模块打包，但不额外运行构建测试或端到端验证。不会调用套餐升级接口。Cloudflare R2 是按量计费产品，免费额度不是自动停用的硬上限；当前保留 6 个约 399 MiB 的包约占 2.51 GB，其他桶对象和未完成分片也占用额度。

## OTA 与下载约定

- 落地页和版本元信息可以公开查看；下载安装需要密码。
- `POST /api/install` 同源校验、限制输入长度、恒定时间密码比较，使用 Workers 原生限流，每 IP 每节点约 20 次/分钟。
- manifest URL 默认有效 10 分钟，IPA URL 默认有效 2 小时；两种凭证分别绑定资源用途与版本 ID。
- iOS 系统 GET/HEAD 请求独立验签，不依赖 Cookie、IP、User-Agent、Referer 或浏览器登录。
- 有效期内允许重复请求和 Range 续传；下载凭证到期后开始的新请求会拒绝，需要重新获取入口。
- manifest 使用真实 `CFBundleIdentifier` 和 `CFBundleVersion`，XML 内容转义，安装协议 URL 正确编码。
- IPA 直接转发 R2 流，支持单区间、开放结束区间、suffix Range 和 If-Range；无效/多区间 Range 忽略后返回 200，合法越界返回 416。
- 不使用公共 R2 URL、Pages、KV、D1、Durable Objects 或额外服务器。

## 日志与错误

应用不记录密码、密钥、认证头、请求体或完整签名 URL。Worker 仅输出固定错误代码、状态与清理数量；关闭自动 Workers invocation logs、traces 和 Logpush，避免附带完整请求 URL。不要直接开启会记录完整请求的实时 tail 或外部访问日志。

发布脚本输出阶段、分片进度、版本标识和固定安装页链接。Wrangler 调试日志落盘关闭，CLI 异常不输出可能包含凭据的原始响应。飞书失败不会重复签名或上传；若飞书服务收到消息但响应在网络中丢失，恢复通知仍可能重复发送。

## iPhone 验收清单

- [ ] 在已登记的 iPhone Safari 打开安装页；错误密码被拒绝。
- [ ] 正确密码获得安装入口；点击后出现 iOS 系统安装确认。
- [ ] 安装后能打开应用，包名、版本和签名符合预期。
- [ ] 飞书中的固定版本链接能在 Safari 打开；卡片显示该版本六位密码，不含临时下载链接。
- [ ] 下载中断后系统重新请求/续传正常；超过有效期重新获取入口可继续安装。
- [ ] 发布后推荐版本与历史列表更新；回滚只改变推荐入口。
- [ ] 当前推荐版本禁止下架/删除；其他版本下架后不能重新申请安装或继续请求下载。
- [ ] 保留策略保留最近 5 个历史版本与推荐版本，超过保留数量的 IPA 在宽限期后清理。
- [ ] 更换一个版本的安装密码后，该版本旧密码及后续旧签名请求失效，其他版本不受影响。
- [ ] 在实际 Wi-Fi 与蜂窝网络分别确认 workers.dev 可达与 OTA 下载表现。

本次实现按项目约定进行语法和配置安全检查；真机安装、网络中断恢复、历史清理和端到端 UI 行为由用户验收，不声称已通过真机测试。

## 本地资产工作台

使用项目独立环境运行 `workspace/venv/bin/python -m local_admin.server`，浏览器访问
`http://127.0.0.1:8765/`。安装步骤与阶段验收见 [本地构建平台实施进度](本地构建平台实施进度.md)。
默认发布输入为 `output/signed/Wechat-8.0.81.ipa`。请放入已验收且符合渠道签名要求的成品，或用 `--ipa` 指定。不会自动选取纯净包、历史包或待验收的双插件包。
