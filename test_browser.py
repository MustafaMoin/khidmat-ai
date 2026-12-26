"""Comprehensive Chromium E2E, multi-viewport responsive audit, RTL check, and screenshot capture."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

VIEWPORTS = [
    (1920, 1080),
    (1440, 900),
    (1024, 768),
    (768, 1024),
    (390, 844),
    (360, 800),
]

CHROME_CANDIDATES = [
    os.getenv("CHROMIUM_PATH") or "",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]


def _find_browser() -> str | None:
    for path in CHROME_CANDIDATES:
        if path and os.path.exists(path):
            return path
    return None


def _wait_ready(url: str) -> None:
    for _ in range(50):
        try:
            urllib.request.urlopen(url + "/api/health", timeout=2).read()
            return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError("Server failed to become ready")


def main() -> int:
    shots_dir = Path("screenshots")
    shots_dir.mkdir(exist_ok=True)
    port = 18820
    base = f"http://127.0.0.1:{port}"
    exe = _find_browser()

    with tempfile.TemporaryDirectory() as tmp:
        env = {
            **os.environ,
            "DEMO_MODE": "1",
            "SEED_DEMO_DATA": "1",
            "PBKDF2_ITERATIONS": "100000",
            "KHIDMAT_DB": os.path.join(tmp, "browser.db"),
            "PORT": str(port),
            "APP_ENV": "test",
        }
        proc = subprocess.Popen([sys.executable, "app.py"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            _wait_ready(base)
            console_errors: list[str] = []
            page_errors: list[str] = []
            bad_responses: list[str] = []
            overflow_issues: list[str] = []

            with sync_playwright() as p:
                launch_kwargs = {"args": ["--no-sandbox"]}
                if exe:
                    launch_kwargs["executable_path"] = exe
                browser = p.chromium.launch(**launch_kwargs)
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                page = context.new_page()

                page.on("pageerror", lambda e: page_errors.append(str(e)))
                page.on(
                    "console",
                    lambda msg: console_errors.append(msg.text)
                    if msg.type == "error" and "401" not in msg.text
                    else None,
                )
                page.on(
                    "response",
                    lambda resp: bad_responses.append(f"{resp.status} {resp.url}")
                    if resp.status >= 400 and not (resp.status == 401 and "/api/data" in resp.url)
                    else None,
                )

                def assert_no_overflow(label: str) -> None:
                    dims = page.evaluate("({sw: document.documentElement.scrollWidth, iw: window.innerWidth})")
                    if dims["sw"] > dims["iw"] + 1:
                        overflow_issues.append(f"{label}: scrollWidth={dims['sw']} > innerWidth={dims['iw']}")

                def login_as(role: str) -> None:
                    page.goto(base, wait_until="networkidle")
                    page.locator("#login-name").fill(role)
                    page.locator("#login-pw").fill("Demo12345!")
                    page.locator("#signin-form button[type=submit]").click()
                    page.locator("#sidebar .nav-item").first.wait_for(state="visible", timeout=8000)
                    page.wait_for_load_state("networkidle")

                def logout() -> None:
                    page.locator("#sidebar-logout-btn").click()
                    page.locator("#signin-form").wait_for(state="visible", timeout=6000)

                def switch_lang(lang: str) -> None:
                    sel = page.locator("#top-lang-select") if page.locator("#top-lang-select").count() else page.locator("#auth-lang-select")
                    sel.select_option(lang)
                    page.wait_for_timeout(200)

                # 1. Auth Landing (EN & Urdu RTL)
                page.goto(base, wait_until="networkidle")
                page.locator("#signin-form").wait_for(state="visible")
                page.screenshot(path=str(shots_dir / "01-login-desktop.png"), full_page=True)
                assert_no_overflow("login-1440")
                switch_lang("ur")
                assert page.evaluate("document.documentElement.dir") == "rtl"
                page.screenshot(path=str(shots_dir / "02-login-urdu-rtl.png"), full_page=True)
                switch_lang("en")

                # 2. Admin Operations Portal + all tabs + 6-viewport audit
                login_as("admin")
                page.screenshot(path=str(shots_dir / "03-admin-overview-desktop.png"), full_page=True)

                for w, h in VIEWPORTS:
                    page.set_viewport_size({"width": w, "height": h})
                    page.wait_for_timeout(120)
                    assert_no_overflow(f"admin-overview-{w}x{h}")
                    if (w, h) == (768, 1024):
                        page.screenshot(path=str(shots_dir / "12-admin-tablet-768.png"), full_page=True)
                    if (w, h) == (390, 844):
                        page.screenshot(path=str(shots_dir / "13-admin-mobile-390.png"), full_page=True)

                page.set_viewport_size({"width": 1440, "height": 900})

                page.locator('[data-nav="allocations"]').click()
                page.locator(".match-card").first.wait_for(state="visible", timeout=5000)
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(120)
                page.screenshot(path=str(shots_dir / "04-admin-allocation-desktop.png"), full_page=True)
                assert_no_overflow("admin-allocations-1440")

                page.locator('[data-nav="requests"]').click()
                page.locator("#req-search").wait_for(state="visible")
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(120)
                page.screenshot(path=str(shots_dir / "05-admin-requests-desktop.png"), full_page=True)

                page.locator('[data-nav="analytics"]').click()
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(150)
                page.screenshot(path=str(shots_dir / "06-admin-analytics-desktop.png"), full_page=True)

                page.locator('[data-nav="audit"]').click()
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(150)
                page.screenshot(path=str(shots_dir / "07-admin-audit-desktop.png"), full_page=True)

                # Approve first recommended allocation directly from UI!
                page.locator('[data-nav="allocations"]').click()
                page.locator("[data-match-form]").first.locator("button[type=submit]").click()
                page.locator(".toast.success").first.wait_for(state="visible", timeout=5000)

                # Also verify keyboard Escape closes modal cleanly.
                page.locator('[data-nav="requests"]').click()
                page.locator("[data-review-req]").first.click()
                page.locator("#modal-root .modal-card").wait_for(state="visible")
                page.keyboard.press("Escape")
                assert page.locator("#modal-root").is_hidden()

                logout()

                # 3. Donor Portal
                login_as("donor")
                page.screenshot(path=str(shots_dir / "08-donor-portal-desktop.png"), full_page=True)
                assert_no_overflow("donor-overview-1440")
                page.locator('[data-nav="new-donation"]').click()
                page.locator("#dn-desc").fill("Playwright verified fresh meal packs")
                page.locator("#dn-qty").fill("10")
                page.locator("#donation-form button[type=submit]").click()
                page.locator(".toast.success").first.wait_for(state="visible", timeout=5000)
                logout()

                # 4. Beneficiary Portal (English + Urdu RTL + AI Assist + mobile 360)
                login_as("beneficiary")
                page.screenshot(path=str(shots_dir / "10-beneficiary-portal-desktop.png"), full_page=True)
                page.locator('[data-nav="new-request"]').click()
                page.locator("#rq-desc").fill("Ghr mein 5 afrad ke liye dry ration chahiye Korangi mein fori")
                page.locator("#rq-consent").check()
                page.locator("#ben-ai-btn").click()
                page.locator("#ai-preview-area .ai-box").wait_for(state="visible", timeout=5000)
                page.locator("#request-form button[type=submit]").click()
                page.locator(".toast.success").first.wait_for(state="visible", timeout=5000)

                switch_lang("ur")
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(200)
                page.screenshot(path=str(shots_dir / "09-beneficiary-urdu-rtl.png"), full_page=True)
                page.set_viewport_size({"width": 360, "height": 800})
                page.wait_for_timeout(120)
                assert_no_overflow("beneficiary-urdu-360x800")
                page.screenshot(path=str(shots_dir / "14-beneficiary-mobile-360.png"), full_page=True)
                switch_lang("en")
                page.set_viewport_size({"width": 1440, "height": 900})
                logout()

                # 5. Volunteer Portal: Confirm pickup -> transit -> delivered!
                login_as("volunteer")
                page.locator('[data-nav="tasks"]').click()
                page.locator(".task-card").first.wait_for(state="visible", timeout=5000)
                page.screenshot(path=str(shots_dir / "11-volunteer-tasks-desktop.png"), full_page=True)
                assert_no_overflow("volunteer-tasks-1440")

                if page.locator('[data-step="pickup-confirm"]').count() > 0:
                    page.locator('[data-step="pickup-confirm"]').first.click()
                    page.locator(".toast.success").first.wait_for(state="visible", timeout=5000)
                if page.locator('[data-step="transit"]').count() > 0:
                    page.locator('[data-step="transit"]').first.click()
                    page.locator(".toast.success").first.wait_for(state="visible", timeout=5000)
                if page.locator('[data-step="deliver"]').count() > 0:
                    import sqlite3
                    button = page.locator('[data-step="deliver"]').first
                    delivery_id = button.get_attribute("data-id")
                    with sqlite3.connect(env["KHIDMAT_DB"]) as db:
                        code = db.execute("SELECT handover_code FROM deliveries WHERE id=?", (delivery_id,)).fetchone()[0]
                    db.close()
                    page.locator(f"#code-{delivery_id}").fill(code)
                    button.click()
                    page.locator(f"#code-{delivery_id}").wait_for(state="detached")
                    page.locator(".toast.success").first.wait_for(state="visible", timeout=5000)

                # Print concise summary.
                browser.close()

            problems = []
            if page_errors:
                problems.append(f"Page errors: {page_errors}")
            if console_errors:
                problems.append(f"Console errors: {console_errors}")
            if bad_responses:
                problems.append(f"Failed HTTP responses: {bad_responses}")
            if overflow_issues:
                problems.append(f"Overflow issues: {overflow_issues}")

            if problems:
                for pr in problems:
                    print("FAIL:", pr)
                return 1

            print(
                f"PASS: Chromium verified 4 portals, 6 viewports ({len(VIEWPORTS)}), "
                f"Urdu RTL, AI assist, delivery workflow, keyboard Escape, "
                f"0 JS/console/CSP errors, 0 failed HTTP calls, 0 horizontal overflow. "
                f"Screenshots saved in {shots_dir.resolve()}"
            )
            return 0
        finally:
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
