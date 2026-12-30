# 上游打包脚本说明

本目录中的 macOS、Windows、fnOS 原生打包脚本来自上游 [Cue](https://github.com/Mukicheung/Cue)。X_Cue 0.8.10 只验证了源码运行与 Docker 部署，**没有重新构建或实机验证这些原生安装包**。

飞牛 NAS 请使用仓库根目录的 [`docker-compose.fnos.yml`](../docker-compose.fnos.yml)，它是 X_Cue 的 host 网络部署方式，可直接访问官方迅雷本机接口。
