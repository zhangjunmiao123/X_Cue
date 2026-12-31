# AGENTS.md · X_Cue（基于 Cue）AI 二次开发契约

把本仓库拖进你的 AI 编程工具（Antigravity / Cursor / Codex）时，AI 可通过本文件快速定位核心模块并安全扩展功能。

> X_Cue 0.9.10 是 Cue 的迅雷改版：原 115 网盘接入（`p115.py`、扫码/目录 API、网页绑定流程）已移除。下载器只有 `xunlei.py`（官方迅雷 NAS 客户端 LocalNas）和可选旧版 `cd2.py`。不要重新引入 115 登录、Cookie 或云盘离线接口。

## 一、设计约束

1. **零前端构建链**：Web 界面位于 `cinebridge/static/`（原生 `index.html` + `style.css` + `app.js`），修改后刷新浏览器即刻生效，不引入 Node/Webpack/Vite 打包步骤。
2. **全本地加密存储**：所有连接配置、Cookie 与任务队列均由 `cinebridge/core.py` 中的 `Store` 存入本地 SQLite，敏感字段自动经本地密钥加密；新增任何第三方连接器时严禁明文打印或外传用户凭据，并同步在脱敏诊断接口屏蔽新凭据键名。
3. **测试先行**：修改检索优选、去重或下载器逻辑后，运行 `.venv/bin/pytest -q` 确保全套单元测试通过。

## 二、核心目录与扩展切入点

- `cinebridge/engine.py`：核心调度引擎（检索缓存、豆瓣基线与增量同步、自动按设置优选画质、后台定时轮询线程）。
  - 想改「豆瓣多用户 Follow」或「历史高分电影自动归档」：从 `Engine` 的同步循环与 `DoubanSource` 切入。
- `cinebridge/featured.py`：精选页公共数据层，按 movie/tv/anime/douban/douban_annual/mikan 主分组输出 `groups` 与 `categories`。AniList 提供动画近期热门、当季新番、高分（前三项 Top 100，分页）与 18 个类型（Top 50）；Simkl 用网站榜单页提供电影/剧集今日热门、最受期待/今年热门、高分（前三项 Top 100）与全量类型（Top 50，共 59 个子标签）；豆瓣提供 6 个固定榜（Top 100）、28 个电影分类榜（Top 50）和 2026 年度 17 个电影榜单集合，按天缓存。`FeaturedLocalizer` 另存中文标题/简介/年份/地区/导演/主演缓存：优先使用设置页加密保存的 TMDB 令牌，其次 `TMDB_READ_ACCESS_TOKEN` 环境变量，再尝试 Mikan/豆瓣；豆瓣回退支持别名/年份匹配和 rexxar 简介接口。设置页令牌用本地 master key 加密后存入 settings，不能回显或写入日志/仓库，API 只返回是否配置与来源。
- `cinebridge/mikan.py`：Mikan Project 公开 RSS 与番组表页面，提供季度/星期/剧场版/OVA 浏览、字幕组解析（`/api/mikan/bangumi/{id}/groups`）、选择字幕组后追番、首次“追番并下载”/“仅追番”、RSS 追番、按集去重、按画质偏好提交下载器；不保存 Mikan 账号密码。海报由同源 `/api/mikan/image/...` 代理，不放开 CSP。榜单与追番本身不要求 TMDB；中文元数据才可选使用 TMDB。
- `cinebridge/connectors.py`：片单源与检索源协议层（`DoubanSource`、`GatewaySource`、`AlistSource`、`JsonSource`、自托管 `ProwlarrSource` 以及画质打分优选函数 `choose_candidate`）。
  - 想自定义画质优先级（例如优先 `1080P` 小体积、或强制要求带 `中文字幕` / `杜比视界`）：直接调整 `choose_candidate`。
- `cinebridge/xunlei.py` / `cinebridge/cd2.py`：下载器实现层。
  - 想接入 `qBittorrent`、`Transmission`、`Aria2` 等下载器：实现同构的 `prepare(folder)`、`submit(magnet, folder)`、`status(info_hash, folder)`、`media_files(folder)`、`close()` 接口，并在 `engine.py` 的 `DRIVE_KINDS` 与 `_default_downloader` 注册。
  - `xunlei.py` 每次从官方迅雷客户端页面读取临时 `pan-auth`，不写入数据库或日志；新增敏感字段时必须同步更新核心的脱敏逻辑和测试。
- `cinebridge/app.py`：FastAPI 本地 HTTP 接口与鉴权中间件（含 `/api/shortcut/*` 手机侧键识屏接口、自建片单 `/api/playlists*` 接口与脱敏诊断导出）。
- `cinebridge/static/`：120Hz 弹簧物理 3D Cover Flow 海报舞台、搜索抽屉与设置弹窗前端实现。
- `scripts/`：macOS / Linux (`install.sh`, `X_Cue-Mac.command`) 与 Windows (`install.ps1`, `X_Cue-Windows.bat`) 安装脚本，已指向 X_Cue 仓库；X_Cue 0.9.10 优先使用 Docker。
