"""End-to-end checks for search, swap, date change and no-data flows.
Run: python e2e_v3.py [base_url]   (default http://127.0.0.1:5173)
"""
import sys
from playwright.sync_api import sync_playwright, expect

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5173"
results = []

def check(name, fn):
    try:
        fn()
        results.append((name, "PASS"))
    except Exception as exc:
        results.append((name, "FAIL " + str(exc).splitlines()[0][:200]))

def pick(page, label, text, code):
    box = page.get_by_role("combobox", name=label, exact=True)
    box.click()
    box.fill(text)
    page.locator(".airport-list button", has_text="(" + code + ")").first.click()

def heading(page):
    return page.locator(".results-heading").inner_text()

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    page = browser.new_page(viewport={"width": 1366, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def search_khi_lhe():
        page.goto(BASE + "/", wait_until="networkidle")
        pick(page, "Origin", "KHI", "KHI")
        pick(page, "Destination", "Lahore", "LHE")
        page.locator('input[aria-label="Departure date"]').fill("2027-01-16")
        page.get_by_role("button", name="Search fares").click()
        page.wait_for_selector("#lowest-fare-card", timeout=20000)
        h = heading(page)
        assert "Karachi" in h and "Lahore" in h and "16 Jan" in h, h
        body = page.inner_text("body")
        assert "Scanning fares" not in body
        assert "Saved data: Saved snapshot data" not in body
        assert "Credits spent" not in body
    check("search KHI-LHE on 2027-01-16 shows matching heading", search_khi_lhe)

    def swap():
        page.get_by_role("button", name="Swap origin and destination").click()
        expect(page.get_by_test_id("stale-results")).to_be_visible()
        page.get_by_role("button", name="Search fares").click()
        page.wait_for_timeout(2500)
        h = heading(page)
        assert h.index("Lahore") < h.index("Karachi"), h
        assert page.get_by_test_id("stale-results").count() == 0
    check("swap marks old results and new search shows Lahore to Karachi", swap)

    def date_change():
        page.locator('input[aria-label="Departure date"]').fill("2027-01-09")
        expect(page.get_by_test_id("stale-results")).to_be_visible()
        page.get_by_role("button", name="Search fares").click()
        page.wait_for_timeout(2500)
        h = heading(page)
        assert "9 Jan" in h, h
        assert page.locator('input[aria-label="Departure date"]').input_value() == "2027-01-09"
    check("date change updates heading to the selected date", date_change)

    def travellers_change():
        page.locator('select[aria-label="Travellers"]').select_option("2")
        expect(page.get_by_test_id("stale-results")).to_be_visible()
        page.get_by_role("button", name="Search fares").click()
        page.wait_for_timeout(2500)
        assert "total for 2 travellers" in page.locator("#lowest-fare-card").inner_text()
    check("traveller change invalidates and totals show 2 travellers", travellers_change)

    def no_data():
        page.locator('select[aria-label="Travellers"]').select_option("1")
        page.locator('input[aria-label="Departure date"]').fill("2027-01-20")
        page.get_by_role("button", name="Search fares").click()
        empty = page.locator(".empty-state")
        expect(empty).to_be_visible(timeout=20000)
        t = empty.inner_text()
        assert "Lahore (LHE) to Karachi (KHI) on 2027-01-20" in t, t
        assert "Nearest dates with saved fares" in t, t
        assert "Set a fare alert" in t, t
        assert "20 Jan" in heading(page), heading(page)
        empty.locator(".alt-dates button").first.click()
        page.wait_for_selector("#lowest-fare-card", timeout=20000)
    check("no-data screen names route and date, offers alternatives and alert", no_data)

    def no_data_route():
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_selector("#lowest-fare-card", timeout=20000)
        pick(page, "Origin", "KHI", "KHI")
        pick(page, "Destination", "LHE", "LHE")
        pick(page, "Destination", "Multan", "MUX")
        page.get_by_role("button", name="Search fares").click()
        page.wait_for_timeout(3000)
        body = page.inner_text("body")
        assert "No saved fares for" in body or "saved fare" in body.lower(), body[:300]
    check("route without data does not show old cards as current", no_data_route)

    def agent_two():
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_selector("#lowest-fare-card", timeout=20000)
        q = page.get_by_label("Ask the LangChain agent")
        q.fill("cheapest ticket Karachi to Lahore for 2 people")
        page.get_by_role("button", name="Run agent").click()
        ans = page.get_by_test_id("agent-answer")
        expect(ans).to_be_visible(timeout=30000)
        page.wait_for_timeout(1500)
        assert page.get_by_test_id("agent-answer").count() == 1
        assert page.locator("#agent-booking-answer").count() == 0
        t = page.get_by_test_id("agent-total").inner_text()
        assert "Total for 2 travellers" in t, t
        assert page.locator("#lowest-fare-card").is_visible()
        assert page.locator(".fare-card").count() > 0
        print("AGENT TOTAL:", t)
    check("agent for 2 travellers shows one answer with total and keeps results", agent_two)

    def mobile_layout():
        m = browser.new_page(viewport={"width": 360, "height": 740})
        m.goto(BASE + "/", wait_until="networkidle")
        m.wait_for_selector("#lowest-fare-card", timeout=20000)
        hdr = m.locator(".topbar").bounding_box()
        btn = m.locator(".search-button").bounding_box()
        assert hdr["height"] < 56, hdr
        assert btn["y"] + btn["height"] <= 740, btn
        assert m.locator(".bottom-nav").is_visible()
        assert m.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 0
        m.close()
    check("360x740: header under 56px, search button above fold, bottom nav, no overflow", mobile_layout)

    def how_page():
        page.goto(BASE + "/how-it-works", wait_until="networkidle")
        assert "How FareRadar finds" in page.inner_text("body")
    check("how-it-works page loads", how_page)

    browser.close()

for name, status in results:
    print(status[:4], name, "" if status == "PASS" else status)
print("console page errors:", errors)
sys.exit(0 if all(s == "PASS" for _, s in results) and not errors else 1)
