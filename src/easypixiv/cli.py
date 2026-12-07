"""Command-line interface and GUI launcher for EasyPixivDownload."""

from __future__ import annotations

import argparse
from typing import Sequence

from easypixiv import __version__
from easypixiv.config import ConfigStore, clamp_thread_count
from easypixiv.downloader import DownloadService
from easypixiv.parser import parse_artwork_inputs


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level argument parser."""
    parser = argparse.ArgumentParser(
        prog="easypixiv",
        description="EasyPixivDownload v3 — Pixiv 作品批量下载器（不带子命令时默认启动 GUI）",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("gui", help="启动图形界面（默认）")

    dl_parser = subparsers.add_parser("download", help="在命令行中下载一个或多个 Pixiv 作品")
    dl_parser.add_argument(
        "targets",
        nargs="+",
        help="Pixiv 作品 URL 或数字 ID（支持多个）",
    )
    dl_parser.add_argument(
        "-o",
        "--output",
        dest="output_dir",
        default=None,
        help="下载输出根目录（覆盖配置中的 download_dir）",
    )
    dl_parser.add_argument(
        "-j",
        "--threads",
        dest="threads",
        type=int,
        default=None,
        help="并发下载线程数（1-16）",
    )
    dl_parser.add_argument(
        "--no-open",
        action="store_true",
        help="下载完成后不自动打开输出目录",
    )

    subparsers.add_parser("login", help="打开浏览器登录 Pixiv 并保存 Cookie 到配置文件")

    set_cookie_parser = subparsers.add_parser(
        "set-cookie",
        help="直接保存 PHPSESSID 到本地配置（无需启动浏览器）",
    )
    set_cookie_parser.add_argument(
        "phpsessid",
        help="Pixiv 的 PHPSESSID 值（或 PHPSESSID=... 字符串）",
    )

    subparsers.add_parser("clear-cookies", help="清除本地配置文件中保存的 Pixiv 登录 Cookie")

    return parser


def _cli_prompt_login(message: str) -> None:
    print(f"\n{message}")
    input("完成后请按 Enter 键继续…")


def _run_download_cli(args: argparse.Namespace) -> int:
    store = ConfigStore()
    targets = parse_artwork_inputs(" ".join(args.targets))
    if not targets:
        print("错误：未提供有效的 Pixiv 作品 URL 或 ID。")
        return 1

    service = DownloadService(config_store=store)
    has_failure = False
    for idx, target in enumerate(targets, start=1):
        print(f"\n[{idx}/{len(targets)}] 正在处理: {target}")
        try:
            result = service.download_one(
                url_or_id=target,
                on_log=print,
                prompt_login=_cli_prompt_login,
                download_dir=args.output_dir,
                thread_count=clamp_thread_count(args.threads) if args.threads is not None else None,
                open_folder_on_finish=False if args.no_open else None,
            )
            if result.failed > 0 or result.cancelled:
                has_failure = True
        except Exception as exc:
            print(f"❌ 处理 {target} 失败: {exc}")
            has_failure = True

    return 1 if has_failure else 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for CLI and GUI."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command is None or args.command == "gui":
        from easypixiv.gui.main_window import run_gui

        return run_gui()

    if args.command == "download":
        return _run_download_cli(args)

    if args.command == "login":
        service = DownloadService(config_store=ConfigStore())
        service.run_login(prompt_login=_cli_prompt_login, on_log=print)
        return 0

    if args.command == "set-cookie":
        store = ConfigStore()
        try:
            store.set_phpsessid(args.phpsessid)
        except ValueError as exc:
            print(f"错误: {exc}")
            return 1
        print(f"已保存 PHPSESSID 到 {store.config_path}。")
        return 0

    if args.command == "clear-cookies":
        store = ConfigStore()
        store.clear_cookies()
        print(f"已清除 {store.config_path} 中保存的登录 Cookie。")
        return 0

    parser.print_help()
    return 1
