# X_Cue 0.1.0 — 基于 Cue 的迅雷改版

- 移除 115 网盘登录、Cookie、扫码、目录浏览与离线接口，代码中不再依赖 115 服务。
- 新增官方迅雷 NAS 客户端 LocalNas 适配器（`cinebridge/xunlei.py`）：读取客户端页面临时令牌，调用 `device/info`、`drive/v1/about`、`drive/v1/task`、`drive/v1/tasks`，不把令牌写入磁盘。
- 搜索结果的“下载器打开”改为“迅雷下载”，点击直接把磁力提交到 NAS 迅雷；自动下载模式改为“迅雷自动下载”。
- 提供飞牛 NAS host 网络 Compose（默认 8767，避免与已有 Cue 的 8766 冲突）。
- 保留原 Cue 的豆瓣追更、3D 海报舞台、纯复制磁力、iPhone 侧键接口、CD2 兼容和本地加密存储；保留上游 LICENSE 与署名。
- 测试：115 passed, 1 skipped（新增迅雷适配器/后端/前端回归测试）。

## 上游 Cue 历史发布说明（保留作溯源；其中 115 功能已在 X_Cue 中移除）

# v2.0.0 — Cue 2.0 正式发布

产品正式升级为 **Cue 2.0**（「想看电影？Cue 一下就好」）：

- **3D 弧形海报 Cover Flow 舞台**：120Hz 连续弹簧物理引擎与动态环境光场，开箱第 0 秒直达 4K 精选与私人片单舞台。
- **115 原生扫码免装 CloudDrive2**：手机 115 App 扫一扫即可完成绑定、目录浏览与离线自动入库；同时完整保留无网盘「纯复制磁力」极简模式与旧版 CD2 兼容。
- **三端零门槛一键部署**：支持 Mac / Linux / Windows 免预装 Python 与 Docker 自动绿色引导启动，以及飞牛 NAS（fnOS）免下载源码直接粘贴 Compose 国内直连镜像秒启动。
- **iPhone 侧键（Action Button）识屏入库**：内置全平台通用 `/api/cue/shortcut` 接口与 Apple 公证签名快捷指令 `Cue识屏入库.shortcut`。
- **公开在线沙盒体验站**：新增 `CUE_DEMO_MODE=1` 只读安全沙盒模式（官方体验站 `https://cue.mukicheung.com`），零凭据串号风险。
- **跨平台与重度影迷加固**：跨平台文件锁完整兼容 Windows / macOS / Linux，豆瓣超 1500 部想看片单自动优雅截断保留最新基线。

# v0.3.1 — 云端检索公开

- 首次启动自动添加「云端检索」连接，无需授权即可搜索与解析磁力。
- 已有的独立授权继续可用。
