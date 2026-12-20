"""Exercise the rendered UI on a local server in CI."""
import shutil
import sys
import time
from subprocess import Popen
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


def check():
    url = "http://127.0.0.1:8090/"
    for _ in range(50):
        try:
            with urlopen(url, timeout=1) as response:
                assert response.headers["Cache-Control"] == "no-store"
                break
        except OSError:
            time.sleep(.2)
    else:
        raise RuntimeError("dashboard did not start")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which("google-chrome"))
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        page.get_by_text("Release gates", exact=True).wait_for(timeout=8000)
        assert page.locator("details").count() == 11
        page.get_by_text("Uncertainty", exact=True).click()
        assert "Brier loss" in page.locator("body").inner_text()
        page.get_by_role("checkbox").check()
        page.locator("details").nth(5).locator("summary").click()
        assert "TDI-01" in page.locator("body").inner_text()
        page.set_viewport_size({"width":375, "height":800})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    process = Popen([sys.executable, "-m", "aitrust", "centre", "runtime/demo.json"])
    try:
        check()
    finally:
        process.terminate()
        process.wait(timeout=10)
