# EasyPixivDownload v3

基于 Python + PySide6 + DrissionPage 的 Pixiv 作品原图批量下载器（支持插画、多页漫画、动图 Ugoira zip）。

## 核心特性

- **API 优先、免浏览器直连**：已有有效登录态时直接请求 Pixiv `/ajax/illust/{id}` 接口获取原图链接，无需每次启动浏览器
- **多层自动回退**：官方接口不可用时自动切入 DrissionPage 浏览器页内接口、页面 DOM 智能识别（自动展开“查看更多”与懒加载收集），最后支持用户自定义 CSS 选择器兜底
- **并发流式下载**：使用连接池 `requests.Session` 多线程流式写入 `.part` 临时文件并原子重命名，支持已存在文件自动跳过、瞬时错误重试（`429` / `5xx`）与随时取消
- **批量输入支持**：同时兼容标准作品 URL、带语言前缀 URL、旧版 `illust_id=` 链接以及纯数字作品 ID，支持多行/逗号/空格批量下载
- **GUI + CLI 双模式**：提供 PySide6 图形界面与命令行子命令，本地 `pixiv_config.json` 持久化保存登录 Cookie 与偏好设置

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
│       ├── browser.py           # DrissionPage 浏览器控制与 DOM 回退
│       ├── cli.py               # 命令行解析与调度
│       ├── config.py            # pixiv_config.json 原子读写与兼容性加载
│       ├── cookies.py           # Pixiv Cookie 过滤、校验与格式转换
│       ├── downloader.py        # 流式并发下载器与 DownloadService 编排
│       ├── models.py            # 核心数据结构定义
│       ├── parser.py            # 作品 ID 解析、原图 URL 还原与路径安全化
│       ├── selector.py          # 可选 Playwright 可视化元素选择器
│       └── gui/
│           ├── main_window.py   # PySide6 主窗口
│           └── workers.py       # 后台下载 / 登录 / 选择器工作线程
└── tests/                       # pytest 自动化测试套件
```

## 环境准备

- Python **3.10+**（推荐 3.12）
- 本机已安装 Chromium 内核浏览器（Chrome / Edge，供首次登录或浏览器回退使用）

安装依赖：

```bash
pip install -r requirements.txt
```

或者以可编辑模式安装：

```bash
pip install -e ".[dev]"
```

> 如需使用“可视化元素选择器”兜底功能，请额外安装可选依赖：
>
> ```bash
> pip install playwright
> playwright install chromium
> ```

## 使用方法

### 1. 图形界面（默认）

```bash
python main.py
```

或安装后直接运行：

```bash
python -m easypixiv
```

首次使用或登录态失效时，点击 **“🔐 登录 Pixiv”** 在弹出浏览器中完成登录并确认，Cookie 会自动保存到工作区根目录的 `pixiv_config.json`。之后即可输入单个或多个作品链接 / 数字 ID 一键下载。

### 2. 命令行模式（CLI）

```bash
# 查看帮助
python main.py --help

# 登录并保存 Cookie
python main.py login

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
- `expand_selector` / `pic_selector` / `title_selector`：可选 CSS 选择器兜底配置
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
