# Ad Hoc 打包发布

在项目根目录运行（需要 Python 3、curl、Xcode、MonkeyDev，以及可用的开发、分发签名身份）：

```bash
./scripts/package-adhoc.sh
./scripts/package-adhoc.sh --description "修复问题，更新内测版本"
```

新增设备在 Apple 后台启用后，可分两步发布。先单独申请描述文件：

```bash
./scripts/package-adhoc.sh --prepare-profile --require-udid 00008101-000A1C3E1234567E
```

此命令用 fastlane 和 App Store Connect 团队 API 密钥为 `bear.bluedxhook.com` 创建一份带时间戳的 Ad Hoc 描述文件，旧描述文件继续保留。密钥需要有创建描述文件的权限。脚本从现有配置读取 `APPLE_KEY_ID` 和 `APPLE_ISSUER_ID`，默认读取 `~/.appstoreconnect/private_keys/AuthKey_<KEY_ID>.p8`，可用 `APPLE_KEY_PATH` 指定其他路径。申请日志保存在本次产物目录的 `profile.log`。

看到「描述文件已就绪」和目标 UDID 后，执行第二步：

```bash
./scripts/package-adhoc.sh --require-udid 00008101-000A1C3E1234567E
```

第二步从同一产物父目录的 `profiles/<Team ID>/` 读取准备好的描述文件，检查设备清单、有效期和本地签名身份，再开始编译。导出时明确指定其 UUID 和证书，上传前再次检查 IPA 中的 UUID 和目标设备。可以重复传 `--require-udid` 指定多台设备。

也可以只执行第二条命令，缺少可用描述文件时会先申请。直接运行不带参数的命令会优先使用本脚本已准备的描述文件，首次使用且未指定设备时沿用 Xcode 自动签名。`--ipa` 配合 `--require-udid` 可以在上传已有包前检查其设备清单。

MonkeyDev 禁止直接执行 `archive`。脚本先以 `bluedXHook` Scheme 的 Release 配置正常 `build`，保留 MonkeyDev 注入、branding 和签名流程，再把最终 App 与 dSYM 组装为 `.xcarchive`，交给 Xcode 使用 `release-testing`（Xcode 16+ 对 Ad Hoc 的命名）重新分发签名导出。Team ID 默认为项目现有的 `UDPNB3LZ37`，可用 `--team` 覆盖。测试设备需要已加入分发描述文件。构建日志为 `build.log`，导出日志为 `export.log`。

蒲公英默认读取 `/Users/bear/Desktop/ziyun/buildScript/projects/projectZiyun/.env` 中的 `PGYER_API_KEY`，支持 `--config /path/to/.env`，进程环境变量优先。飞书从本地文件 `BluedX/.secrets/feishu.env` 读取 `FEISHU_WEBHOOK` 和可选的 `FEISHU_SECRET`，同名环境变量优先。该文件不纳入 Git。

每次运行使用 `build/adhoc/<时间>/`，可用 `--output` 更换父目录。流程结束时自动删除本次的 `DerivedData` 编译缓存和 `.xcarchive` 归档；蒲公英发布成功后还会删除 `export` 目录（包含 IPA），即使后续飞书通知失败也会清理。保留日志、导出配置、已准备的描述文件及发布记录。未确认发布成功时保留导出包用于重试，需要时手动删除；通过 `--ipa` 指定的文件始终保留。强制终止进程、断电等情况可能来不及清理。此前运行留下的目录不会自动删除。

上传按[蒲公英官方快速上传流程](https://www.pgyer.com/doc/view/api_upload)执行，等待发布成功后才发送飞书成功通知；构建或上传失败会尝试发送失败通知。

上传失败时，可以跳过构建上传已有包：

```bash
./scripts/package-adhoc.sh --ipa "/absolute/path/bluedXHook.ipa"
```

如果蒲公英已发布、只有飞书通知失败，脚本会保留并输出下载地址，以非零状态退出，无需重新上传。`--ipa` 不转换签名，请传入已有 Ad Hoc 包。

构建及导出时每 15 秒输出耗时和当前阶段；导出时还会显示 Xcode 分发日志目录，并摘要提示证书检查、描述文件创建、重签名等阶段。上传时显示 curl 进度条，蒲公英后台发布时逐次显示轮询状态。Release 构建最多等待 30 分钟，Ad Hoc 导出默认最多等待 15 分钟，可用 `--export-timeout 1200` 调整。超时后停止相关子进程，再发送失败通知并清理。飞书成功通知在蒲公英发布完成后发送；构建、导出或上传仍在进行时不会发送成功通知。脚本修改只对下次运行生效。
