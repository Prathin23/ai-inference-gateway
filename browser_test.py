from playwright.sync_api import sync_playwright, expect

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1350, "height": 990})
    page.goto("http://localhost:8101")
    page.get_by_role("button", name="Compare both").click()
    expect(page.get_by_test_id("result")).to_contain_text("Paris", timeout=15000)
    expect(page.get_by_test_id("result")).to_contain_text("Atlas")
    expect(page.get_by_text("swift → atlas").first).to_be_visible()
    page.screenshot(path="artifacts/dashboard.png")
    browser.close()
