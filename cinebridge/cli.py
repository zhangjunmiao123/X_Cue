"""The command line is a client of the exact same API as the Web UI."""

import argparse
import base64
import contextlib
import getpass
import json
import os
import sys
from pathlib import Path

import httpx


def parser():
    p = argparse.ArgumentParser(prog="x-cue", description="X_Cue（基于 Cue）· 搜片、豆瓣追更、迅雷自动下载")
    p.add_argument("--url", default=os.environ.get("CINEBRIDGE_URL", "http://127.0.0.1:8766"))
    p.add_argument(
        "--data", default=os.environ.get("CINEBRIDGE_DATA", str(Path.home() / ".local/share/cinebridge"))
    )
    sub = p.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="启动 Web、API 与后台任务")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8766)
    sub.add_parser("token", help="显示本机访问密钥（只在私有终端使用）")
    for name in ("status", "tasks", "library", "watchlist"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--json", action="store_true")
    search = sub.add_parser("search", help="搜索用户自己的资源源")
    search.add_argument("query")
    search.add_argument("--json", action="store_true")
    imp = sub.add_parser("import", help="导入磁力或种子，不自动下载")
    imp.add_argument("--title", required=True)
    group = imp.add_mutually_exclusive_group(required=True)
    group.add_argument("--magnet")
    group.add_argument("--torrent", type=Path)
    imp.add_argument("--year", type=int)
    imp.add_argument("--json", action="store_true")
    download = sub.add_parser("download")
    download.add_argument("resource_id")
    download.add_argument("--to", default="", help="多个下载连接时选择连接")
    download.add_argument("--json", action="store_true")
    export = sub.add_parser("export", help="把搜索结果导出为逐行磁力链接")
    export.add_argument("query")
    for action in ("cancel", "retry"):
        cmd = sub.add_parser(action)
        cmd.add_argument("task_id")
        cmd.add_argument("--json", action="store_true")
        if action == "retry":
            cmd.add_argument(
                "--confirm-not-submitted",
                action="store_true",
                help="已手动确认迅雷 / CD2 没有此任务，允许重试不确定的提交",
            )
    conn = sub.add_parser("connections")
    conn.add_argument("--json", action="store_true")
    conn_sub = conn.add_subparsers(dest="action")
    add = conn_sub.add_parser("add")
    add.add_argument("--kind", choices=["xunlei", "cd2", "alist", "json", "gateway", "prowlarr"], required=True)
    add.add_argument("--name", required=True)
    add.add_argument("--endpoint", required=True)
    add.add_argument("--root", default="/")
    add.add_argument("--download-path", default="", help="迅雷默认下载目录（需已在官方迅雷客户端中存在）")
    add.add_argument("--auto-category", action="store_true", help="迅雷按标题自动分流到剧集/动画/合辑目录")
    add.add_argument("--min-free-gb", default="", help="迅雷下载前要求目标磁盘保留的最小空间（GB）")
    add.add_argument("--token-file", type=Path, help="从文件读取第三方令牌，避免进入 shell 历史")
    add.add_argument("--no-token", action="store_true")
    add.add_argument("--json", action="store_true")
    bundle = conn_sub.add_parser("import", help="导入独立用户的检索授权文件")
    bundle.add_argument("file", type=Path)
    bundle.add_argument("--json", action="store_true")
    test = conn_sub.add_parser("test")
    test.add_argument("id")
    test.add_argument("--json", action="store_true")
    subscribe = sub.add_parser("subscriptions")
    subscribe.add_argument("--json", action="store_true")
    subs = subscribe.add_subparsers(dest="action")
    add = subs.add_parser("add")
    add.add_argument("--name", required=True)
    add.add_argument("--user", required=True)
    add.add_argument("--statuses", nargs="+", choices=["wish", "do", "collect"], default=["wish"])
    add.add_argument("--auto-download", action="store_true")
    add.add_argument("--import-history", action="store_true")
    add.add_argument("--to", default="")
    add.add_argument("--json", action="store_true")
    sync = subs.add_parser("sync")
    sync.add_argument("id")
    sync.add_argument("--json", action="store_true")
    return p


def main():
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            reconf(encoding="utf-8", errors="replace")
    args = parser().parse_args()
    directory = Path(args.data)
    if args.command in ("serve", "token"):
        from .core import Store, detect_lan_ip, is_container_env

        try:
            store = Store(directory)
        except PermissionError as exc:
            print(f"启动失败：{exc}", file=sys.stderr)
            raise SystemExit(1) from None
        if args.command == "token":
            print(store.token)
            return
        import uvicorn

        from .app import create_app

        pid_path = store.directory / "serve.pid"
        my_pid = str(os.getpid())
        with contextlib.suppress(OSError):
            pid_path.write_text(my_pid + "\n", encoding="utf-8")

        if args.host in ("0.0.0.0", "::"):
            print(f"X_Cue (本机) -> http://127.0.0.1:{args.port}", flush=True)
            lan_ip = detect_lan_ip()
            if lan_ip:
                print(f"X_Cue (局域网) -> http://{lan_ip}:{args.port}", flush=True)
            elif is_container_env():
                print(
                    f"X_Cue (容器模式) -> 请在浏览器打开 http://<你的NAS局域网IP>:{args.port}（请勿使用 172.17/18 等容器内部 IP）",
                    flush=True,
                )
        else:
            print(f"X_Cue -> http://{args.host}:{args.port}", flush=True)
        print("本地模式，无需登录", flush=True)
        try:
            uvicorn.run(
                create_app(directory), host=args.host, port=args.port, access_log=False, log_level="warning"
            )
        finally:
            with contextlib.suppress(OSError):
                if pid_path.exists() and pid_path.read_text(encoding="utf-8").strip() == my_pid:
                    pid_path.unlink()
        return
    try:
        token = os.environ.get("CINEBRIDGE_TOKEN")
        if not token:
            token_path = Path(os.environ.get("CINEBRIDGE_TOKEN_FILE", str(directory / "admin.token")))
            try:
                token = token_path.read_text(encoding="utf-8").strip() if token_path.exists() else ""
            except OSError as exc:
                raise ValueError(f"无法读取令牌文件：{token_path}") from exc
        with httpx.Client(
            base_url=args.url,
            headers={"Authorization": "Bearer " + token} if token else {},
            timeout=300,
            follow_redirects=False,
            trust_env=False,
        ) as http:

            def request(path, body=None):
                r = http.get("/api" + path) if body is None else http.post("/api" + path, json=body)
                if not r.is_success:
                    try:
                        detail = r.json().get("detail", "请求失败")
                    except ValueError:
                        detail = "服务请求失败"
                    raise ValueError(detail if isinstance(detail, str) else "参数验证失败")
                return r.json()

            cmd = args.command
            if cmd in ("status", "tasks", "library", "watchlist"):
                result = request("/overview" if cmd == "status" else "/" + cmd)
            elif cmd in ("search", "export"):
                from urllib.parse import quote

                result = request("/search?q=" + quote(args.query))
                if cmd == "export":
                    if result["errors"]:
                        raise ValueError("部分资源源失败，未导出不完整结果")
                    if len(result["items"]) > 100:
                        raise ValueError("单次最多导出 100 条，请缩小搜索范围")
                    lines = [
                        request("/resources/" + r["id"] + "/resolve", {})["magnet"] for r in result["items"]
                    ]
                    print("\n".join(lines))
                    return
            elif cmd == "import":
                body = {"title": args.title, "magnet": args.magnet or "", "year": args.year}
                if args.torrent:
                    try:
                        st = args.torrent.stat()
                        if st.st_size > 8 * 1024 * 1024:
                            raise ValueError("种子文件超过 8 MiB")
                        raw_t = args.torrent.read_bytes()
                    except OSError as exc:
                        raise ValueError(f"无法读取本地种子文件：{args.torrent}") from exc
                    body["torrent"] = base64.b64encode(raw_t).decode()
                result = request("/import", body)
            elif cmd == "download":
                result = request("/tasks", {"resource_id": args.resource_id, "downloader_id": args.to})
            elif cmd in ("cancel", "retry"):
                result = request(
                    "/tasks/" + args.task_id + "/" + cmd,
                    {"confirm_not_submitted": getattr(args, "confirm_not_submitted", False)},
                )
            elif cmd == "connections":
                if args.action == "import":
                    try:
                        st = args.file.stat()
                        if st.st_size > 16384:
                            raise ValueError("授权文件过大")
                        raw_bundle = args.file.read_text(encoding="utf-8")
                    except OSError as exc:
                        raise ValueError(f"无法读取本地授权文件：{args.file}") from exc
                    try:
                        bundle = json.loads(raw_bundle)
                        if (
                            not isinstance(bundle, dict)
                            or not isinstance(bundle.get("url"), str)
                            or not isinstance(bundle.get("token"), str)
                            or not bundle["token"]
                        ):
                            raise ValueError()
                    except ValueError:
                        raise ValueError("授权文件格式不正确") from None
                    result = request(
                        "/connections",
                        {
                            "name": "云端检索",
                            "kind": "gateway",
                            "config": {"url": bundle["url"], "token": bundle["token"]},
                        },
                    )
                elif args.action == "add" and args.kind == "xunlei":
                    cfg = {"url": args.endpoint}
                    if args.download_path:
                        cfg["download_path"] = args.download_path
                    if args.auto_category:
                        cfg["auto_category"] = "1"
                    if args.min_free_gb:
                        cfg["min_free_gb"] = args.min_free_gb
                    result = request(
                        "/connections",
                        {
                            "name": args.name,
                            "kind": "xunlei",
                            "config": cfg,
                        },
                    )
                elif args.action == "add":
                    if args.token_file:
                        try:
                            secret = args.token_file.read_text(encoding="utf-8").strip()
                        except OSError as exc:
                            raise ValueError(f"无法读取令牌文件：{args.token_file}") from exc
                    elif args.no_token:
                        secret = ""
                    else:
                        secret = getpass.getpass("服务访问令牌：")
                    result = request(
                        "/connections",
                        {
                            "name": args.name,
                            "kind": args.kind,
                            "config": {
                                "url": args.endpoint,
                                "token": secret,
                                **({} if args.kind in ("gateway", "prowlarr") else {"root": args.root}),
                            },
                        },
                    )
                elif args.action == "test":
                    result = request("/connections/" + args.id + "/test", {})
                else:
                    result = request("/connections")
            elif cmd == "subscriptions":
                if args.action == "add":
                    result = request(
                        "/subscriptions",
                        {
                            "name": args.name,
                            "user_id": args.user,
                            "statuses": args.statuses,
                            "auto_download": args.auto_download,
                            "import_history": args.import_history,
                            "downloader_id": args.to,
                        },
                    )
                elif args.action == "sync":
                    result = request("/subscriptions/" + args.id + "/sync", {})
                else:
                    result = request("/subscriptions")
            if getattr(args, "json", False):
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                items = result.get("items") if isinstance(result, dict) else result
                if isinstance(items, list):
                    for row in items:
                        print(
                            "  ".join(str(row.get(k, "")) for k in ("id", "title", "name", "status", "year"))
                        )
                    print(f"共 {len(items)} 条")
                    if isinstance(result, dict) and result.get("errors"):
                        print("部分资源源搜索失败，请检查连接", file=sys.stderr)
                else:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
    except ValueError as exc:
        msg = str(exc).strip() or "请检查参数与本地服务连接"
        print(f"操作失败：{msg}", file=sys.stderr)
        raise SystemExit(1) from None
    except EOFError:
        print("操作失败：当前终端无法交互输入令牌，请改用 --token-file 或 --no-token。", file=sys.stderr)
        raise SystemExit(1) from None
    except (OSError, httpx.HTTPError):
        print("操作失败：无法连接本地服务，请确认 X_Cue 已启动并检查参数。可用 --help 查看命令。", file=sys.stderr)
        raise SystemExit(1) from None
