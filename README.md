# X_Cue

**基于 [Cue](https://github.com/Mukicheung/Cue) 的二次开发：把 115 网盘接入换成飞牛 NAS 上的官方迅雷。**

保留 Cue 的豆瓣「想看」、3D 海报舞台、纯复制磁力、iPhone 侧键识屏和本地加密存储；新增迅雷下载、AniList/Simkl 每日精选与 Mikan 追番自动下载。

![X_Cue 0.3.1 精选页实机预览](docs/featured-0.3.1.jpg)

> 项目主页：[zhangjunmiao123/X_Cue](https://github.com/zhangjunmiao123/X_Cue)
>
> 上游项目：[Mukicheung/Cue](https://github.com/Mukicheung/Cue)（当前基于提交 `f20856d`）

## 它做了什么

- **移除 115**：不再包含 115 登录、扫码、Cookie、离线任务或网盘目录逻辑，也不再依赖第三方 115 API。
- **连接官方迅雷 NAS 客户端**：通过官方迅雷客户端在本机发布的页面令牌调用它的 `device/*`、`drive/v1/*` 接口，属于 LocalNas 模式。
- **结果列表一键提交**：每条片源的“下载器打开”改为“迅雷下载”，点击后直接把磁力提交给 NAS 上已登录的官方迅雷；未连接迅雷时会提示并打开设置。
- **自动下载模式**：可把豆瓣新「想看」自动交给 NAS 迅雷下载。界面上仍保留“纯复制磁力”模式。
- **自动选片清晰度**：默认“1080P 优先”，也可选择“最高画质优先（4K 优先）”或“仅 1080P”；只影响自动选片，手动搜索仍会列出全部清晰度。
- **迅雷任务面板**：在“列表 / 任务 → 迅雷任务”中查看官方迅雷客户端任务、进度、文件大小、估算速度和 ETA、目标目录，并可删除远端任务。
- **自动分类与磁盘保护**：可选按标题自动分流到剧集 / 动画 / 合辑目录；提交前检查目标磁盘剩余空间，低于“最低保留空间（GB）”时拒绝提交。
- **精选页重构**：按动画 / 电影 / 剧集切换分类，展示 AniList 动画榜单、新番日历和 Simkl 电影/剧集趋势；3D 舞台、可滚动 Top 20 侧榜、完整简介与作品详情，每日缓存更新。
- **Mikan 追番自动下载**：在“追番”抽屉粘贴 Mikan 番剧 RSS、番剧页面链接或 ID；X_Cue 间隔检查 RSS，按集号去重，并按清晰度偏好把新剧集提交给迅雷。
- **旧的 CD2 兼容保留**：CD2 仍可作为备用下载连接；存在迅雷连接时优先使用迅雷。

## 重要边界（请先读）

1. **X_Cue 不直接登录迅雷云盘账号，也不伪造令牌。** 它使用的是 NAS 上官方迅雷客户端自己提供给前端的临时 `pan-auth` 令牌；令牌只在内存中读取，不写入磁盘或日志。
2. **下载发生在 NAS 迅雷设备上，不是“迅雷云盘离线保存”。** 任务会进入官方迅雷客户端的本机/设备下载队列。X_Cue 可以选择官方迅雷客户端已有的某个下载目录，留空则使用迅雷默认目录。本机 API 中已经存在的“offline / 已存到云盘”任务属于迅雷客户端的其他任务类型，X_Cue 0.4.1 不创建、不管理这类云盘任务。
3. **这些本机接口不是公开文档 API。** 迅雷客户端或飞牛系统升级后，接口、字段或端口可能变化；如失效，需要在官方迅雷里先完成登录/验证，并更新 X_Cue 的适配器。
4. **迅雷限制仍然生效，包括免费账号的每日任务配额、会员权限和客户端登录状态。** 本工具不绕过这些限制。
5. **精选和追番使用第三方公共接口。** AniList、Simkl、Mikan、TMDB（配置后）与豆瓣均可能限流、调整接口或临时不可用；X_Cue 会保留上一次成功缓存，但不能保证更新永远成功。榜单与追番不要求 TMDB 令牌；TMDB 只用于可选的中文资料补全。AniList、Simkl 或 Mikan 账号也不需要。

## 飞牛 NAS（fnOS）快速部署

> 你的 NAS 已有官方迅雷应用在运行，并已登录。先确认官方迅雷可以正常新建下载任务。

### 1. 准备

- 飞牛 NAS 已安装 Docker 与 Docker Compose；
- 官方迅雷应用已安装并登录；
- 不占用已有 Cue 的 8766 端口。本配置使用 **8767**。

### 2. 拉取并启动（host 网络）

在 NAS 的终端或应用中心 Docker → Compose 中执行：

```bash
git clone https://github.com/zhangjunmiao123/X_Cue.git
cd X_Cue
docker compose -f docker-compose.fnos.yml up -d --build
```

这个 Compose 使用 `network_mode: host`，因为飞牛官方迅雷默认把本机 API 监听在 `127.0.0.1:23754`，只有 host 网络或同机进程才能直接访问。本仓库的配置源码位于 [docker-compose.fnos.yml](./docker-compose.fnos.yml)。

启动后访问：

```text
http://<你的 NAS 局域网 IP>:8767
```

如果你的 8767 已被占用，修改 `docker-compose.fnos.yml` 里的 `--port 8767` 与 `command` 后重启。若你的迅雷本机端口不是 23754，可查看迅雷数据目录下的 `pan-xunlei-com.port`，或向官方迅雷页面确认。

如果 Docker Hub 无法拉取 `python:3.13-slim`，但本机已经通过 Cue 留有 `cue.mukicheung.com/mukicheung/cue:latest` 镜像，可以用它作为 Python 运行时回退构建：

```bash
X_CUE_DOCKERFILE=Dockerfile.local-base docker compose -f docker-compose.fnos.yml up -d --build
```

该回退文件会删除旧 Cue 镜像中的应用代码与包元数据，再复制 X_Cue 源码，因此最终运行的镜像不包含 115 适配器；它只复用 Python 3.13 和第三方依赖。

### 3. 在 X_Cue 中连接迅雷

1. 打开右上角 **设置 → 影片去向 → 迅雷自动下载**；
2. 在“官方迅雷客户端地址”填 `http://127.0.0.1:23754`（fnOS 默认地址）；
3. 可选：在“默认下载目录”填官方迅雷客户端已有的目录，例如 `/vol2/1000/【电影】/`；留空则使用迅雷默认目录；
4. 点 **连接迅雷**。X_Cue 会读取官方迅雷页面中的临时令牌，校验 `/device/info`、配额及所填下载目录后保存；
5. 连接成功后，搜索结果每条的次要操作是 **迅雷下载**；自动模式下主按钮是 **存迅雷**；
6. 在「飞牛影视」等媒体服务器中把该下载目录加入媒体库。

> X_Cue 的“默认下载目录”只影响 X_Cue 提交的迅雷任务：X_Cue 会从迅雷的下载路径历史解析目录 ID，并在提交时同时写入 `parent_folder_id` 和 `parent_folder_path`，不会修改官方迅雷客户端里的全局默认设置。填写的目录必须出现在迅雷客户端的下载目录列表中，并且已在迅雷里使用过（有下载路径记录），否则保存或提交会失败并提示。只传路径而不传目录 ID 会被迅雷忽略并回落到默认下载目录。

同一设置区还提供：

- **读取目录**：从官方迅雷读取下载目录，输入框会给出可用目录的下拉建议；没有迅雷目录 ID 的分类目录会在提示里列出。
- **最低保留空间（GB）**：默认使用 10GB；设为 `0` 可关闭磁盘保护。该值保存在连接配置 `min_free_gb`。
- **自动分类**：开启后按标题识别剧集（如 `S01E01`、`全10集`）、动画、合集，并优先使用迅雷中已有目录 ID 的对应分类目录；分类目录不可用时回落到默认目录，并在 X_Cue 任务消息里提示。这个功能不会绕过迅雷目录 ID 的限制。
- **迅雷任务面板**：在 X_Cue 中点击“列表 / 任务”，切到“迅雷任务”标签；面板列出官方迅雷客户端中的设备下载任务，可刷新和删除。当前官方迅雷 NAS 客户端的本地接口对暂停/继续请求返回成功但不生效，因此 X_Cue 不提供可用的远程暂停/继续按钮；需要暂停/继续时请在官方迅雷客户端内操作。速度/ETA 由 X_Cue 根据进度变化估算，不是迅雷官方字段。

> 如果 X_Cue 不在迅雷所在的 NAS 上（例如跑在另一台电脑或普通 bridge 网络容器里），请在设置里填写能访问到官方迅雷本机 API 的地址；默认 `127.0.0.1` 只对同机/host 网络有效。

## 其他部署方式

### 仅用纯复制磁力 / CD2 / 已能从别处访问迅雷地址

通用 `compose.yaml` 使用普通端口映射，默认 `8766`：

```bash
docker compose up -d --build
```

```yaml
services:
  x-cue:
    build: .
    image: x-cue:local
    container_name: x-cue
    restart: unless-stopped
    ports:
      - "8766:8766"
    volumes:
      - x-cue-data:/data
volumes:
  x-cue-data:
```

在这个模式下，`http://127.0.0.1:23754` 是**容器自己**的 127.0.0.1，不是 NAS 的。要把 X_Cue 指向 NAS 迅雷，需使用 host 网络，或让迅雷监听一个容器可达的地址。飞牛上推荐直接使用上面的 host 网络配置。

### 从源码运行（开发）

需要 Python 3.11+。Windows 建议设置 `PYTHONUTF8=1`。

```bash
python -m venv .venv
# Linux/macOS
. .venv/bin/activate
# Windows PowerShell
# .\.venv\Scripts\Activate.ps1

pip install -r requirements.lock
pip install pytest
python -m cinebridge serve --host 0.0.0.0 --port 8767
```

开发时也可用 `CINEBRIDGE_DATA` 指定数据目录；Docker 内默认 `/data`。程序包名仍叫 `cinebridge`，这是为了兼容 Cue 的内部模块与测试；命令行入口同时提供 `cinebridge` 和 `x-cue`。

## 使用说明

- **豆瓣「想看」**：在设置里粘贴豆瓣主页链接/ID，绑定后会建立历史基线，后续新点“想看”的影片才会自动处理。
- **自动下载**：进入设置选择“迅雷自动下载”；X_Cue 会把新片通过迅雷适配器提交给 NAS 迅雷。
- **自动选片清晰度**：设置 → 影片去向中可选“最高画质优先（4K 优先）”“1080P 优先（默认）”或“仅 1080P”。只影响豆瓣自动追更与 iPhone 识屏自动入库；手动搜索不受影响。选择“1080P 优先”时，没有 1080P 才回落到其他分辨率；选择“仅 1080P”时，没有 1080P 会继续等待。
- **手动提交**：搜索结果行右侧点“迅雷下载”，或高级设置里的“手动提交磁力链”选择“存到迅雷”。
- **纯复制磁力**：不自动提交任务，保留复制磁力入口；“迅雷下载”按钮在已连接迅雷时仍可手动使用。
- **迅雷任务**：在“列表 / 任务”切到“迅雷任务”查看官方迅雷客户端里的设备下载任务，支持刷新和删除；删除任务是否同时删除已下载文件由迅雷客户端决定，X_Cue 不会额外删除文件。
- **iPhone 侧键识屏**：沿用 Cue 的 `/api/cue/shortcut` 接口与快捷指令下载入口。
- **精选页**：底部导航点“精选”进入。顶部可在当季新番、动画趋势、热门电影、热门剧集、新番日历、高分/口碑榜、动画电影、热血冒险、恋爱日常之间切换；左侧海报舞台可拖拽/滚轮，右侧 Top 20 侧榜可上下滚动、自动定位当前条目并可点击聚焦海报，点击中心海报立即搜索片源。舞台下方显示多行简介与资料摘要，点“展开简介与更多资料”可查看完整简介、集数/时长、题材、制作公司、评分、导演/演员和外部条目链接。
- **Mikan 追番**：点击底部“追番”打开抽屉。把 Mikan 番剧 RSS 链接、`/Home/Bangumi/<ID>` 页面链接或纯番剧 ID 粘贴到“添加追番”即可；可在 Mikan 选择具体字幕组后复制对应 RSS。抽屉里可以手动检查、暂停单个番剧的自动下载、删除追番、切换全局自动下载开关。

## 迅雷适配器实现了什么

适配器位于 [`cinebridge/xunlei.py`](./cinebridge/xunlei.py)：

| 能力 | 官方迅雷本地接口 |
|---|---|
| 读取登录态/设备 | `GET /` 页面中的 `uiauth` → `pan-auth`；`GET /device/info` |
| 账号与配额 | 从设备信息读取账号/设备；`GET /drive/v1/about?with_quotas=...` |
| 提交任务 | `POST /drive/v1/task`，类型为 `user#download-url`，磁力放在 `params.url` |
| 默认下载目录 | 连接配置可选 `download_path`；从 `/device/download_paths` 取目录 ID，提交时同时写入 `params.parent_folder_id` 和 `parent_folder_path` |
| 下载目录列表 | `GET /device/info` 的 downloads + `GET /device/download_paths`，返回路径、可用性、分类和剩余空间 |
| 自动分类 | 识别电影/剧集/动画/合集标题；只在对应分类目录已有目录 ID 时分流，否则回落并在任务消息提示 |
| 磁盘保护 | 从 downloads 的 `usage`/`limit` 计算剩余空间；低于 `min_free_gb` 时在提交前拒绝 |
| 任务面板 | 合并默认列表和设备 space，显示进度/大小/估算速度/ETA/目标目录 |
| 查询进度 | `GET /drive/v1/tasks`，按 `info_hash` 匹配 `user#download-url` / `user#download` |
| 去重保护 | 提交前先查询同一 `info_hash`，重试不会重复创建任务 |
| 删除任务 | `DELETE /drive/v1/tasks?task_ids=<id>&space=<space>`；任务面板可删除，并会取消匹配的 X_Cue 任务记录 |
| 完成判定 | 以迅雷任务 `PHASE_TYPE_COMPLETE` 为准，文件路径取 `params.real_path` |

X_Cue 不把迅雷令牌写入 `connections` 配置或 SQLite；每次请求时从官方客户端页面重新读取。页面令牌失效时自动刷新一次。

## 精选与追番数据源

榜单排名仍使用从 NAS 网络实测可直连的公共数据源，不依赖 TMDB。TMDB 仅作为可选的中文资料补全来源：

| 区域 | 数据源 | 内容 | 更新方式 |
|---|---|---|---|
| 动画 | AniList 公开 GraphQL | 当季新番、动画趋势、新番日历、高分动画、热血冒险、恋爱日常、动画电影 | 每个上海自然日刷新一次；按集/媒体去重 |
| 电影与剧集 | Simkl 公开 Trending | 热门电影、口碑电影、热门剧集、口碑剧集 | 每个自然日刷新一次；口碑榜为本周趋势榜内评分排序 |
| 中文资料（可选） | TMDB API（代码使用 `api.tmdb.org`） | 中文标题、中文简介、题材、评分与 TMDB 条目链接 | 配置令牌后后台按条目补全并缓存 |
| 追番 | Mikan Project 公开 RSS | 监测新剧集并提交迅雷 | 每 10 分钟检查一次 |

- 精选页共 11 个分类：AniList 7 个（动画与日历）、Simkl 4 个（电影与剧集）；不再包含本地静态电影分类。每个分类按钮悬停可查看来源，页面顶部和侧榜底部也会显示当前来源。
补充说明：

- 精选页的 AniList/Simkl 数据按自然日写入 SQLite；同一自然日内刷新页面不会重复请求。第三方暂时不可用时保留上一次成功缓存的榜单，并在页面标记为“缓存”。
- 页面图片由 X_Cue 从固定的 `s4.anilist.co` / `simkl.in` 图片域名代理到同源 `/api/featured/image/...` 并缓存在数据目录；前端只拿到同源路径。
- Mikan 追番只读取公开 RSS，不需要也不保存 Mikan 账号密码；账号登录后的“我的订阅”不会同步，建议在 Mikan 选好番剧/字幕组后复制 RSS。
- 添加追番时会把当前 RSS 条目作为基线，之后的新剧集才会自动下载。任务标题会带“番剧”前缀，以便迅雷侧尝试路由到动画目录；每 10 分钟检查一次，默认按照“自动选片清晰度”的 1080P 优先策略选片，合集/多集包会跳过。

### 启用 TMDB 中文资料（推荐）

1. 在 TMDB 账号的 API 设置中生成或重置一个 **API Read Access Token（v4）**；
2. 给 X_Cue 容器设置环境变量 `TMDB_READ_ACCESS_TOKEN`。`compose.yaml` 与 `docker-compose.fnos.yml` 已声明该变量的透传；请在 NAS 的环境变量设置或 Compose 外部环境配置中提供，**不要把令牌写进仓库、Compose 文件或聊天记录**；
3. 重启容器。榜单仍由 AniList/Simkl 决定；后台会自动按条目读取 TMDB 的中文标题和简介并缓存。之后加入令牌时，旧的 Mikan/豆瓣缓存条目也会自动重新补全；
4. `/api/cue/featured` 响应中的 `localization.tmdb_configured` 可用来确认容器是否识别到令牌，该字段不会返回令牌本身。

> 当前 NAS 访问豆瓣公开页面会被限流；动画仍会尝试通过 Mikan 获取中文标题，但电影/剧集的中文资料只在 TMDB 配置后才比较可靠。TMDB 令牌只从环境变量读取，不写入仓库、SQLite 或服务日志。

## CLI

```bash
# 添加迅雷连接（不会询问令牌；服务端会访问官方迅雷进行校验）
cinebridge connections add --kind xunlei --name "飞牛迅雷" --endpoint "http://127.0.0.1:23754" --download-path "/vol2/1000/【电影】/" --min-free-gb 10 --auto-category

# 测试已保存的连接
cinebridge connections test <connection-id>

# 导入一个磁力并提交到迅雷
cinebridge import --title "Example" --magnet "magnet:?xt=urn:btih:..."
cinebridge download <resource-id> --to <connection-id>
```

## 测试

```bash
PYTHONUTF8=1 .venv/bin/python -m pytest -q
```

本次开发环境（Windows / Python 3.12 / Node 20+ 在 PATH 中）的结果为：**145 passed, 1 skipped**。测试覆盖：

- `tests/test_xunlei.py`：页面令牌读取、配额解析、请求头 `pan-auth`、提交体、去重、状态映射、401 后刷新、错误脱敏、API 连接保存/测试/解绑、引擎完成判定、前端使用“迅雷下载”而不再使用本机 `magnet:` 下载器；
- `tests/test_xunlei.py` 还覆盖豆瓣「想看」的新增条目在迅雷自动模式下是否被加入启用中的迅雷连接。
- `tests/test_xunlei.py` 还覆盖默认下载目录的校验、`parent_folder_path` 提交参数，以及前端下载目录输入框。
- `tests/test_xunlei.py` 还覆盖自动分类路由与回落、磁盘空间保护、跨默认/设备 space 的任务列表和删除，以及任务 API 的刷新/删除流程。
- `tests/test_ux_fixes.py` 覆盖自动选片清晰度偏好、默认设置、设置 API，以及豆瓣自动追更引擎实际按偏好选片。
- `tests/test_featured.py` 覆盖 AniList 分类与新番日历、Simkl 电影/剧集榜单、自然日缓存、失败回退与退避、同源图片代理、精选 API 与前端必需控件。
- `tests/test_featured_localize.py` 覆盖 TMDB 中文资料优先路径、Mikan 中文标题与续季匹配、豆瓣兜底、缓存复用、模糊动画格式的电影回落、`2h 23m` 时长解析，以及超过 240 字的简介保存。
- `tests/test_mikan.py` 覆盖 Mikan 链接归一化、RSS/磁力/集数/清晰度解析、首次基线不下载、新集去重、1080P 偏好与合集跳过、自动下载开关、追番 API 的添加/更新/删除，以及引擎自动创建下载任务的联动。
- 原有 API、引擎、豆瓣、海报、CD2、CLI、安全和发布检查测试。

测试需要 Node 在 PATH 中（仅一个前端 URL 校验用例会在 Node 中执行前端片段），以及 `tzdata`（Windows Python 下 `zoneinfo` 需要）。

## 隐私与安全

- 迅雷临时令牌只读入内存，不写入数据库、日志、诊断导出或仓库；
- X_Cue 继续使用 Cue 的本地 Fernet 加密保存私有源令牌、CD2 令牌等配置；
- 本地服务默认无登录闸门，但请只在家庭局域网/Tailscale 中使用；外网访问请启用 Cue 原有的外网访问密码保护；
- 不要把 `8767` 直接暴露到公网，也不要将 NAS 的迅雷本机端口映射到公网；
- 本工具不是 SSRF 隔离沙箱：配置连接地址属于管理员能力。

## 已知限制

- X_Cue 0.4.1 **不创建迅雷云盘离线任务**，只操作官方迅雷 NAS 客户端的设备下载任务；
- 不提供网盘文件/目录浏览器；X_Cue 只能选择迅雷客户端已配置且已有路径 ID 的下载目录；
- 当前官方迅雷 NAS 客户端不支持通过本地接口暂停/继续任务；X_Cue 任务面板提供查看和删除，删除任务不一定删除已下载文件；
- 迅雷任务列表接口没有原生的速度/ETA 字段；X_Cue 面板中的速度和 ETA 是根据进度、文件大小和采样时间估算的，首轮刷新可能暂缺且可能不准确；
- 自动分类只对迅雷已返回目录 ID 的分类目录生效，缺失时落到默认目录并提示；
- 精选榜单为每日缓存，不是实时榜单；Simkl“口碑榜”是本周热门榜内评分排序，不等同于全站历史高分榜；
- Mikan 没有官方 API，X_Cue 按公开 RSS 解析；合集/多集包会被跳过，首次添加不会补下历史剧集。同一集如果先出现了较低清晰度版本并在某轮检查中被提交，之后才出现 1080P/4K 版本时不会重复下载；
- X_Cue 使用 `mikanime.tv` 作为 Mikan 的公开 RSS 域名（`mikanani.me` 在本次 NAS 网络不可达）；若 Mikan 更换域名或 RSS 结构变化，需要更新适配器；
- 自动追番依赖迅雷或 CD2 已连接；迅雷侧若没有可用的动画目录 ID，仍会按现有分类回落到默认下载目录；
- 不绕过迅雷账号配额、会员限制或客户端验证；
- 官方迅雷本机接口未公开，升级后可能需要重新适配；
- 迅雷客户端必须保持运行且已登录；
- 仓库中原有的上游桌面端/套件打包脚本（macOS/Windows/fnOS 原生包）未随 X_Cue 0.4.1 重新打包和验证；本项目当前推荐 Docker 部署。原 Cue 的这些入口仍在仓库中作为上游代码保留，安装时请认准本仓库源码构建的镜像/容器。
- `scripts/` 下的安装器已改为指向 X_Cue 仓库并使用 X_Cue 版本检查，但本轮只验证了语法与仓库指向，未在 macOS / Windows 实机运行；飞牛 NAS 请直接使用 Docker Compose。

## 许可与署名

X_Cue 是 [Cue](https://github.com/Mukicheung/Cue) 的衍生作品，保留上游作者 **Mukicheung** 及 Cue 项目的署名，并保留仓库根目录的 `LICENSE` 文件。上游仓库当前的 `LICENSE` 文件是 **Apache License 2.0**（上游 README 历史上曾写 “MIT License”，与其 LICENSE 文件不一致；本仓库以上游 LICENSE 文件为准，不把上游代码重新授权为 MIT）。详见 [`NOTICE`](./NOTICE) 与 [`LICENSE`](./LICENSE)。

Cue 的 3D 海报舞台、检索源协议、豆瓣同步、前端和本地存储等设计与实现来自上游项目；X_Cue 的迅雷适配层、115 移除、界面与测试改造由本仓库维护者完成。

## 免责声明

与 Cue 相同，X_Cue 是本地媒体库自动化管理工具，不托管、不存储、不分发任何音视频文件或种子；不提供公共搜索网站。请只管理你本人合法享有版权或属于公有领域的内容，遵守当地法律与目标服务的条款，支持正版。
