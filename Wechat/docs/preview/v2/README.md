# App Vault V2 本地预览

本目录只用于本地 UI 设计验收，不会上传到 Worker 静态资产中。没有生产密码、私有 R2 凭据或可用下载签名。

```sh
cd /Users/bear/Desktop/HookApps/Wechat
python3 docs/preview/v2/server.py
```

打开 <http://127.0.0.1:4173>。预览服务只监听本机，不开放局域网。关闭终端进程即可停止；可通过 `--port` 更换端口。

默认应用数据来自 `real-catalog.json` 的现网公开快照。它只包含公开版本字段，不接入管理员接口，也不会实时修改或发布应用。服务不会代理任何安装请求到线上；所有密码验证与安装状态都是本地模拟。

演示密码为 `123456`，仅在本地模拟服务使用，与真实版本密码无关。

| 页面/状态 | 本地路径 |
| --- | --- |
| 应用中心，单应用 | `/` |
| 多应用，仅演示数据 | `/?demo=multi` |
| 六个应用及搜索 | `/?demo=many` |
| 空应用中心 | `/?demo=empty` |
| 图标缺失 | `/?demo=missing-icon` |
| 加载中，接口延迟4秒 | `/?demo=loading` |
| 网络错误 | `/?demo=network-error` |
| 微信详情 | `/apps/wechat-pro` |
| 真实历史版本 | `/apps/wechat-pro/history` |
| 历史版本排版演示 | `/apps/wechat-pro/history?demo=history` |
| 长更新日志演示 | `/apps/wechat-pro?demo=long` |
| 无更新日志 | `/apps/wechat-pro?demo=no-notes` |
| 3秒后安装入口过期 | `/apps/wechat-pro?demo=expired` |
| 应用不存在 | `/apps/not-found` |
| 版本不存在/已下架 | `/apps/wechat-pro/releases/missing-version` |

输入错误六位密码查看错误状态；输入演示密码查看“安装入口就绪”状态。点击安装只显示模拟提示，不调用 `itms-services`，不下载 IPA。

二维码和分享使用页面的公开规范路径，不包含密码、授权 token 或 demo 参数。本地二维码指向本机地址，因此跨设备扫码安装不属于本阶段预览能力。正式部署后同一组件会使用正式域名；本阶段严禁未经用户视觉验收直接部署。

真实浏览器截图及审查结果见 `output/playwright/` 和 `docs/ui-v2/`。390×844移动截图为浏览器设备尺寸模拟，不应冒充真实 iPhone Safari 安装测试。
