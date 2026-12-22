"""Run against a built directory using Playwright with Chromium installed."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from threading import Thread
from playwright.sync_api import sync_playwright


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check(page, base):
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('response', lambda r: errors.append(r.url) if r.status >= 400 else None)
    for lang in ('en', 'ru', 'de', 'zh'):
        page.goto(base + '?lang=' + lang)
        assert page.locator('#lang').input_value() == lang
        html_lang = 'zh-Hans' if lang == 'zh' else lang
        for width in (1440, 1024, 390, 320):
            page.set_viewport_size(dict(width=width, height=930))
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (lang, width)
            assert page.evaluate('Array.from(document.querySelectorAll("[data-t]")).every(n=>n.textContent.trim())')
        timeline = page.locator('#timeline')
        timeline.press('End')
        assert timeline.input_value() == '1000'
        page.locator('#run').click()
        page.wait_for_function("document.querySelector('#timeline').valueAsNumber < 900")
        page.locator('#run').click()
        timeline.press('Home')
        assert timeline.input_value() == '0'
        page.locator('.trellis summary').click()
        assert page.locator('.trellis details p').is_visible()
        page.locator('.first-link').click()
        page.locator('#restart').click()
        for step in range(5):
            assert page.locator('#lesson-progress').get_attribute('value') == str(step)
            assert page.locator('#lesson-title').inner_text().strip()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            if step == 2:
                page.locator('[data-net="/MID"]').click()
                assert page.locator('#lesson-board').get_attribute('data-focus') == '/MID'
                page.reload()
                assert page.locator('#lesson-progress').get_attribute('value') == '2'
            if step == 3:
                assert page.locator('#lesson-open').get_attribute('href') == 'report.html#' + lang
            if step == 4:
                assert page.locator('#lesson-open').get_attribute('href').endswith('divider.solder.js#' + lang)
            page.locator('#forward').click()
        assert page.locator('#lesson-progress').get_attribute('value') == '5'
        page.locator('#previous').click()
        assert page.locator('#lesson-progress').get_attribute('value') == '4'
        page.locator('#restart').click()
        assert page.locator('#lesson-progress').get_attribute('value') == '0'
        page.locator('[data-mode=heat]').click()
        assert page.locator('#density').is_visible()
        page.locator('[data-mode=split]').click()
        page.locator('#slider').press('ArrowRight')
        assert page.locator('#slider').input_value() == '35'
        page.locator('#play').click()
        page.wait_for_function('document.querySelector("video").currentTime > 0')
        assert 89 < page.locator('video').evaluate('v=>v.duration') < 91
        page.keyboard.press('Escape')
        for link, target in [('report', '#map'), ('solder', '#app')]:
            page.locator('#' + link).click()
            page.wait_for_selector(target)
            assert page.locator('html').get_attribute('lang') == html_lang
            page.go_back()
        assert not errors, errors
        print(lang, 'OK')
    page.select_option('#lang', 'de')
    page.goto(base)
    assert page.locator('#lang').input_value() == 'de'


if __name__ == '__main__':
    root = Path(sys.argv[1]).resolve()
    assert (root / 'index.html').is_file()
    handler = partial(Quiet, directory=str(root))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as http, sync_playwright() as playwright:
        Thread(target=http.serve_forever, daemon=True).start()
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page()
            page.set_default_timeout(8000)
            check(page, f'http://127.0.0.1:{http.server_port}/')
        finally:
            browser.close()
            http.shutdown()
