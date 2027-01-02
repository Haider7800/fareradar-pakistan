"""Responsive check: every visible element inside main must stay inside its card/container and the viewport,
and must not clip its own content unless it is intentionally scrollable.
Usage: python responsive.py [base_url]
"""
import sys, json
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "https://fareradar-pakistan.vercel.app"
WIDTHS = [320, 360, 375, 390, 412, 430, 1280]

JS = r'''
() => {
  const vw = window.innerWidth;
  const issues = [];
  const main = document.querySelector("main") || document.body;
  const cardSel = ".panel, .fare-card, .lowest-card, .search-panel, .verdict-card, .ground-card, .service-card, .compare-card, .kpi, article, section, details, .calendar-day, .before-fly, footer";
  const label = (el) => {
    const cls = (typeof el.className === "string" ? el.className : "").split(/\s+/).filter(Boolean).slice(0, 3).join(".");
    const txt = (el.innerText || el.value || "").trim().replace(/\s+/g, " ").slice(0, 50);
    return el.tagName.toLowerCase() + (el.id ? "#" + el.id : "") + (cls ? "." + cls : "") + (txt ? ' "' + txt + '"' : "");
  };
  const visible = (el) => {
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return false;
    if (el.closest("[hidden]")) return false;
    // inside closed details
    const d = el.closest("details:not([open])");
    if (d && !el.closest("summary")) return false;
    return true;
  };
  const clippedByAncestor = (el) => {
    // element scrolled out of view inside a horizontal scroller is fine
    let p = el.parentElement;
    while (p && p !== document.body) {
      const cs = getComputedStyle(p);
      if ((cs.overflowX === "auto" || cs.overflowX === "scroll") && p.scrollWidth > p.clientWidth) return true;
      p = p.parentElement;
    }
    return false;
  };
  const els = [...main.querySelectorAll("*"), ...document.querySelectorAll("header *, nav.bottom-nav *, footer *")];
  for (const el of els) {
    if (["SCRIPT", "STYLE", "PATH", "G", "DEFS", "LINEARGRADIENT", "STOP", "ELLIPSE", "RECT", "CIRCLE"].includes(el.tagName.toUpperCase())) continue;
    if (!visible(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.right > vw + 1 || r.left < -1) {
      if (!clippedByAncestor(el)) issues.push({ type: "outside-viewport", el: label(el), left: Math.round(r.left), right: Math.round(r.right), vw });
    }
    const card = el.parentElement && el.parentElement.closest(cardSel);
    if (card && card !== el) {
      const cr = card.getBoundingClientRect();
      const cs = getComputedStyle(card);
      const right = cr.right - parseFloat(cs.borderRightWidth || 0);
      const left = cr.left + parseFloat(cs.borderLeftWidth || 0);
      if ((r.right > right + 1 || r.left < left - 1) && !clippedByAncestor(el)) {
        issues.push({ type: "outside-card", el: label(el), card: label(card).slice(0, 60), right: Math.round(r.right), cardRight: Math.round(right) });
      }
    }
    const cs = getComputedStyle(el);
    const scrollable = ["auto", "scroll"].includes(cs.overflowX);
    if (el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 0 && !scrollable && cs.display !== "inline" && !["SELECT", "INPUT", "TEXTAREA"].includes(el.tagName)) {
      issues.push({ type: "content-clipped", el: label(el), scrollWidth: el.scrollWidth, clientWidth: el.clientWidth, overflowX: cs.overflowX });
    }
    if (scrollable && el.scrollWidth > el.clientWidth + 1) {
      issues.push({ type: "scrollable", el: label(el), scrollWidth: el.scrollWidth, clientWidth: el.clientWidth });
    }
  }
  return { vw, docOverflow: document.documentElement.scrollWidth - vw, issues };
}
'''

def views(page):
    out = {}
    page.goto(BASE + "/", wait_until="networkidle")
    page.wait_for_selector("#lowest-fare-card", timeout=30000)
    page.wait_for_timeout(1200)
    out["results"] = None
    return out

def run_view(page, name, results):
    res = page.evaluate(JS)
    results.append((name, res))

def main():
    summary = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
        for w in WIDTHS:
            page = b.new_page(viewport={"width": w, "height": 900 if w > 800 else 860})
            results = []
            page.goto(BASE + "/", wait_until="networkidle")
            page.wait_for_selector("#lowest-fare-card", timeout=30000)
            page.wait_for_timeout(1500)
            # expand details so hidden sections are checked too
            page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
            run_view(page, "results", results)
            # no-data
            page.locator('input[aria-label="Departure date"]').fill("2027-01-20")
            page.get_by_role("button", name="Search fares").click()
            page.wait_for_selector(".empty-state", timeout=30000)
            page.wait_for_timeout(800)
            run_view(page, "no-data", results)
            # agent
            page.goto(BASE + "/", wait_until="networkidle")
            page.wait_for_selector("#lowest-fare-card", timeout=30000)
            page.get_by_label("Ask the LangChain agent").fill("cheapest ticket Karachi to Lahore for 2 people")
            page.get_by_role("button", name="Run agent").click()
            page.get_by_test_id("agent-answer").wait_for(timeout=30000)
            page.wait_for_timeout(1200)
            page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
            run_view(page, "agent", results)
            # bus / train / compare
            for mode in ["Bus", "Train", "Compare all"]:
                page.goto(BASE + "/", wait_until="networkidle")
                page.get_by_role("tab", name=mode).click()
                page.wait_for_timeout(2500)
                run_view(page, mode.lower().replace(" ", "-"), results)
            # alerts
            page.goto(BASE + "/#alerts", wait_until="networkidle")
            page.wait_for_timeout(3000)
            run_view(page, "alerts", results)
            # how it works
            page.goto(BASE + "/how-it-works", wait_until="networkidle")
            page.wait_for_timeout(2500)
            run_view(page, "how-it-works", results)
            for name, res in results:
                bad = [i for i in res["issues"] if i["type"] != "scrollable"]
                summary.append({"width": w, "view": name, "docOverflow": res["docOverflow"], "failures": len(bad), "issues": bad, "scrollable": [i for i in res["issues"] if i["type"] == "scrollable"]})
            page.close()
        b.close()
    json.dump(summary, open("/workspace/fareradar-fix/last-run.json", "w"), indent=1)
    total = 0
    for s in summary:
        total += s["failures"]
        print(f'{s["width"]} {s["view"]}: failures={s["failures"]} docOverflow={s["docOverflow"]} scrollable={len(s["scrollable"])}')
    print("TOTAL FAILURES", total)
    return total

if __name__ == "__main__":
    sys.exit(1 if main() else 0)
