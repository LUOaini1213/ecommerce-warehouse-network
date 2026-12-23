"""Take the pictures of the web page for the documents (optional).

Not part of run_all: it needs `pip install playwright` and uses the Edge browser of the computer.
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SIZES = {"page_desktop": (1366, 900, False), "page_mobile": (390, 844, True)}


def main():
    folder = ROOT / "docs" / "img"
    folder.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        for name, (width, height, phone) in SIZES.items():
            context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=phone, has_touch=phone)
            page = context.new_page()
            page.goto((ROOT / "web" / "index.html").as_uri())
            page.locator("#h-second").evaluate("(e) => window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 12)")
            page.wait_for_timeout(300)
            page.screenshot(path=str(folder / f"{name}.png"))
            context.close()
        browser.close()


if __name__ == "__main__":
    main()
