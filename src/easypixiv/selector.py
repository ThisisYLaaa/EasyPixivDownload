"""Interactive Playwright visual CSS selector helper."""

from __future__ import annotations

from typing import Any

from easypixiv.cookies import to_playwright_cookies


class ElementSelector:
    """Launch Chromium with stored Pixiv cookies to interactively pick a DOM element."""

    def __init__(
        self,
        target_url: str,
        cookies: list[dict[str, Any]] | None = None,
        headless: bool = False,
    ) -> None:
        self.target_url = target_url
        self.cookies = cookies or []
        self.headless = headless

    def select_element(self) -> dict[str, str]:
        """Open the target page, let the user click and confirm an element, and return tag/class."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError(
                "可视化元素选择器需要可选依赖 playwright。\n"
                "请执行: pip install playwright && playwright install chromium"
            ) from exc

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=self.headless)
            try:
                context = browser.new_context()
                pw_cookies = to_playwright_cookies(self.cookies)
                if pw_cookies:
                    try:
                        context.add_cookies(pw_cookies)
                    except Exception:
                        pass
                page = context.new_page()
                page.goto(self.target_url)
                self._inject_control_panel(page)

                result_holder: dict[str, str] = {}

                def on_confirm(tag: str, cls: str) -> None:
                    result_holder["type"] = tag
                    result_holder["class"] = cls

                page.expose_function("__py_confirm_selection", on_confirm)

                while not result_holder:
                    try:
                        page.wait_for_timeout(300)
                    except Exception:
                        break
                return result_holder
            finally:
                try:
                    browser.close()
                except Exception:
                    pass

    @staticmethod
    def _inject_control_panel(page: Any) -> None:
        page.add_style_tag(
            content="""
            #py-selector-panel {
                position: fixed; top: 20px; right: 20px; width: 400px;
                max-height: 80vh; background: #2d2d2d; color: #eee;
                border-radius: 12px; box-shadow: 0 8px 20px rgba(0,0,0,0.5);
                z-index: 2147483647; font-family: system-ui, sans-serif;
                font-size: 14px; padding: 16px; overflow: auto;
                border: 1px solid #555;
            }
            #py-selector-panel button {
                background: #3a6ea5; color: white; border: none;
                padding: 8px 16px; margin-right: 8px; border-radius: 6px;
                cursor: pointer; font-weight: bold;
            }
            #py-selector-panel button:hover { background: #4d8cd4; }
            #py-selector-panel button:disabled {
                background: #666; cursor: not-allowed;
            }
            #py-selector-panel pre {
                background: #1e1e1e; padding: 10px; border-radius: 6px;
                overflow-x: auto; white-space: pre-wrap; word-wrap: break-word;
                max-height: 300px; border: 1px solid #444; margin-top: 10px;
            }
            #py-selector-status { margin-bottom: 12px; font-weight: bold; }
            .py-error { color: #ff8080; }
            """
        )

        page.add_script_tag(
            content="""
            (function() {
                if (window.__pySelectorInstalled) return;
                window.__pySelectorInstalled = true;

                let isHooking = false;
                let currentElement = null;
                let clickHandler = null;

                const panel = document.createElement('div');
                panel.id = 'py-selector-panel';
                panel.innerHTML = `
                    <div id="py-selector-status">⚪ 未开始</div>
                    <div>
                        <button id="py-start-hook">🔍 开始 Hook</button>
                        <button id="py-confirm" disabled>✅ 确认</button>
                    </div>
                    <div style="margin-top: 12px;">
                        <div>当前选中元素源码：</div>
                        <pre id="py-source-view">(尚未选择)</pre>
                    </div>
                `;
                document.body.appendChild(panel);

                const statusDiv = document.getElementById('py-selector-status');
                const startBtn = document.getElementById('py-start-hook');
                const confirmBtn = document.getElementById('py-confirm');
                const sourcePre = document.getElementById('py-source-view');

                function getElementSource(el) {
                    if (!el) return '(无)';
                    let html = el.outerHTML;
                    if (html.length > 2000) {
                        html = html.substring(0, 2000) + '\\n... (已截断)';
                    }
                    return html;
                }

                function stopHooking() {
                    if (clickHandler) {
                        document.removeEventListener('click', clickHandler, true);
                        clickHandler = null;
                    }
                    isHooking = false;
                    startBtn.textContent = '🔍 开始 Hook';
                    statusDiv.innerHTML = '⚪ 未 Hook';
                }

                function startHooking() {
                    if (isHooking) {
                        stopHooking();
                        return;
                    }
                    clickHandler = function(e) {
                        if (panel.contains(e.target)) return;
                        e.stopPropagation();
                        e.preventDefault();

                        currentElement = e.target;
                        sourcePre.textContent = getElementSource(currentElement);

                        const tag = currentElement.tagName.toLowerCase();
                        const cls = typeof currentElement.className === 'string'
                            ? currentElement.className : '';
                        statusDiv.innerHTML = `🎯 已选中: &lt;${tag}&gt; class="${cls}"`;
                        confirmBtn.disabled = false;
                    };
                    document.addEventListener('click', clickHandler, true);
                    isHooking = true;
                    startBtn.textContent = '⏹ 停止 Hook';
                    statusDiv.innerHTML = '👆 请点击页面上的任意元素...';
                    confirmBtn.disabled = true;
                    currentElement = null;
                    sourcePre.textContent = '(点击元素后显示源码)';
                }

                async function confirmSelection() {
                    if (!currentElement) {
                        alert('请先点击选择一个元素');
                        return;
                    }
                    const tag = currentElement.tagName.toLowerCase();
                    const cls = typeof currentElement.className === 'string'
                        ? currentElement.className : '';
                    stopHooking();
                    statusDiv.innerHTML = `✅ 已确认: &lt;${tag}&gt; class="${cls}"`;
                    startBtn.disabled = true;
                    confirmBtn.disabled = true;
                    try {
                        await window.__py_confirm_selection(tag, cls);
                    } catch (err) {
                        console.error('回调失败:', err);
                        statusDiv.innerHTML += '<br/><span class="py-error">❌ 通信失败</span>';
                    }
                }

                startBtn.addEventListener('click', startHooking);
                confirmBtn.addEventListener('click', confirmSelection);
            })();
            """
        )
