# EasyPixivDownload v3

基于 Python + PySide6 + requests（辅以 DrissionPage 登录/兜底）的 Pixiv 作品原图批量下载器，支持插画、多页漫画与动图 Ugoira zip。

## 核心特性

- **纯 HTTP API 优先**：已有有效 `PHPSESSID` 时直接请求 Pixiv `/ajax/illust/{id}`、`/pages` 与 `/ugoira_meta` 接口拉取原图直链，无需启动浏览器（含 R18/NSFW 作品，需在账号设置开启浏览权限）
- **浏览器辅助兜底**：登录态失效或偶遇风控拦截时，自动通过 DrissionPage 接管本机浏览器完成登录、保存 Cookie 并在页内同源 `fetch` 回退
- **支持免浏览器填 Cookie**：GUI 提供“🔑 填 PHPSESSID”按钮，CLI 提供 `set-cookie` 子命令，直接填入 `PHPSESSID` 即可零浏览器运行
- **并发流式下载**：连接池多线程流式写入 `.part` 临时文件并原子重命名，支持已存在文件自动跳过、瞬时错误重试（`429` / `5xx`）与随时取消
- **批量输入支持**：兼容标准作品 URL、带语言前缀 URL、旧版 `illust_id=` 链接以及纯数字作品 ID，支持多行/逗号/空格批量下载

## 目录结构

```text
.
├── main.py                      # 根目录统一入口（默认启动 GUI，也支持 CLI 子命令）
├── pyproject.toml               # 包配置与 pytest 配置
├── requirements.txt             # 运行依赖清单
├── LICENSE                      # GNU GPL v3.0 许可证
├── src/
│   └── easypixiv/
│       ├── __init__.py          # 版本与包元数据
│       ├── __main__.py          # `python -m easypixiv` 入口
│       ├── api.py               # Pixiv AJAX 接口客户端与载荷解析
│       ├── browser.py           # DrissionPage 浏览器登录与页内 API 兜底
│       ├── cli.py               # 命令行解析与调度
│       ├── config.py            # pixiv_config.json 原子读写与配置管理
│       ├── cookies.py           # Pixiv Cookie 过滤、校验与格式转换
│       ├── downloader.py        # 流式并发下载器与 DownloadService 编排
│       ├── models.py            # 核心数据结构定义
│       ├── parser.py            # 作品 ID 解析与安全路径命名
│       └── gui/
│           ├── main_window.py   # PySide6 主窗口
│           └── workers.py       # 后台下载 / 登录工作线程
└── tests/                       # pytest 自动化测试套件
```

## 环境准备

- Python **3.10+**（推荐 3.12）
- 如需使用“浏览器一键登录”或页内回退，本机需已安装 Chrome / Edge

安装依赖：

```bash
pip install -r requirements.txt
```

或者以可编辑模式安装：

```bash
pip install -e ".[dev]"
```

## 使用方法

### 1. 图形界面（默认）

```bash
python main.py
```

或安装后运行：

```bash
python -m easypixiv
```

首次使用时，可点击 **“🔐 登录 Pixiv”** 在浏览器登录保存会话，或点击 **“🔑 填 PHPSESSID”** 直接粘贴浏览器里的 `PHPSESSID`。之后输入单个或多个作品链接 / 数字 ID 即可并发下载。

### 2. 命令行模式（CLI）

```bash
# 查看帮助
python main.py --help

# 方式 A：弹出浏览器登录并保存 Cookie
python main.py login

# 方式 B：直接写入 PHPSESSID（免浏览器）
python main.py set-cookie 你的PHPSESSID值

# 批量下载（支持 URL 或纯数字 ID）
python main.py download 149312528 https://www.pixiv.net/artworks/12345678 -j 6 --no-open

# 清除本地保存的登录 Cookie
python main.py clear-cookies
```

## 配置文件说明

程序默认在当前工作目录（或环境变量 `PIXIV_DL_HOME` 指定目录）读写 `pixiv_config.json`：

- `url`：最近一次输入的作品地址/批量文本
- `download_dir`：下载根目录（默认 `download`，按作品标题建立子文件夹）
- `thread_count`：并发下载线程数（`1-16`，默认 `5`）
- `open_folder_on_finish`：下载完成后是否自动打开保存目录
- `cookies` / `cookies_saved_at`：本地保存的 Pixiv 登录 Cookie 与时间

> ⚠️ `pixiv_config.json` 包含你的个人登录会话凭证，**切勿提交到公开仓库或分享给他人**（`.gitignore` 已自动忽略该文件及 `download/` 目录）。

## 开发与测试

```bash
python -m pytest -v
```

无图形桌面环境下运行测试可设置：

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -v
```

## 许可证

本项目采用 **GNU General Public License v3.0 (GPL-3.0)** 开源，详见 [LICENSE](LICENSE)。
