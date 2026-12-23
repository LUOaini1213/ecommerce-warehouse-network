"""Take the pictures of the web page for the documents (optional).

Not part of run_all: it needs `pip install playwright` and uses the Edge browser of the computer.
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SIZES = {"page_desktop": (1366, 768, False), "page_mobile": (390, 844, True)}


def main():
    folder = ROOT / "docs" / "img"
    folder.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        for name, (width, height, phone) in SIZES.items():
            context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=phone, has_touch=phone)
            page = context.new_page()
            page.goto((ROOT / "web" / "index.html").as_uri())
            page.wait_for_timeout(300)
            page.screenshot(path=str(folder / f"{name}.png"))
            if not phone:                                    # the cost curve at five times the sample volume
                page.get_by_role("button", name="5 倍", exact=True).click()
                page.add_style_tag(content="section { padding: 4px 16px 16px; }")
                page.locator("section", has=page.locator("#h-scale")).screenshot(path=str(folder / "page_cost_curve.png"))
            context.close()
        browser.close()


if __name__ == "__main__":
    main()
