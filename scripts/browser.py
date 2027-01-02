"""Production browser checks. Only the temporary stationery database is opened."""

import argparse
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.api import create_app
from backend.demo import seed
from backend.model import LOCK, Choice, Model, free_port


class Double:
    def status(self):
        return "ready"

    def select(self, q, items):
        return Choice(ids=list(items)[:3], intent="compare", template="review")


def check(args, db, model):
    free_port(8059)
    seed(db)
    app = create_app(db, model, True, 8059)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=8059,
            log_level="critical",
            access_log=False,
            ws="none",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for i in range(100):
        if server.started:
            break
        time.sleep(0.1)
    assert server.started
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                channel="chrome" if os.name == "nt" else None,
                args=["--disable-background-networking"],
            )
            ctx = browser.new_context(service_workers="block")
            outside = []
            errors = []

            def route(r):
                if urlparse(r.request.url).netloc == "127.0.0.1:8059":
                    r.continue_()
                else:
                    outside.append("external")
                    r.abort()

            ctx.route("**/*", route)
            ctx.route_web_socket(
                "**/*", lambda ws: (outside.append("websocket"), ws.close())
            )
            # Effective 683 CSS pixel layout on a 1366 physical pixel viewport.
            zoom = browser.new_context(
                viewport={"width": 683, "height": 384},
                device_scale_factor=2,
                service_workers="block",
            )
            zoom.route("**/*", route)
            zoom.route_web_socket(
                "**/*", lambda ws: (outside.append("websocket"), ws.close())
            )
            z = zoom.new_page()
            z.goto("http://127.0.0.1:8059")
            expect(z.locator("#ask")).to_be_visible()
            assert z.evaluate("document.documentElement.scrollWidth<=innerWidth")
            z.keyboard.press("Tab")
            z.keyboard.press("Tab")
            z.keyboard.press("Enter")
            expect(z.locator("#note")).to_be_attached()
            z.keyboard.press("Tab")
            z.keyboard.press("Enter")
            expect(z.locator("#custom")).to_be_attached()
            zoom.close()
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda dialog: dialog.accept())
            page.set_default_timeout(9000)

            def click(name):
                page.get_by_role("button", name=name, exact=True).first.click()

            def shot(name):
                page.evaluate("document.fonts.ready")
                assert page.evaluate(
                    "document.documentElement.scrollWidth<=innerWidth"
                ), name
                if args.screens:
                    page.screenshot(
                        path=ROOT / "test-results" / "screens" / (name + ".png"),
                        full_page=page.viewport_size["width"] > 680,
                    )

            page.add_init_script("""new MutationObserver(() => {
              if (document.querySelector('h1.message-user') && !window.rendered)
                window.rendered = performance.now()
              else if (!document.querySelector('h1.message-user')) window.rendered = 0
            }).observe(document,{subtree:true,childList:true})""")

            def ask():
                expect(page.locator("h1.message-user")).to_be_visible(timeout=110000)
                expect(page.locator(".lead[role=status]")).to_be_visible()
                expect(page.locator(".citation").first).to_be_visible()
                print(
                    "request_ms",
                    page.evaluate("""() => {
                    const r=performance.getEntriesByType('resource').filter(r=>r.name.endsWith('/api/ask')).at(-1)
                    const timing=Object.fromEntries(r.serverTiming.map(t=>[t.name,t.duration]))
                    return {request:r.duration,api:timing.api,pipeline:timing.pipeline,
                    middleware_and_serialization:timing.api-timing.pipeline,
                    response_to_DOM:window.rendered-r.responseEnd}
                }"""),
                    flush=True,
                )

            page.goto("http://127.0.0.1:8059")
            expect(page.get_by_text("Hello, Maya.")).to_be_visible()
            for w, h in [
                (360, 800),
                (390, 844),
                (768, 1024),
                (1440, 900),
                (1536, 900),
                (683, 384),
                (1366, 768),
            ]:
                page.set_viewport_size({"width": w, "height": h})
                shot("home" + str(w))
            page.keyboard.press("Tab")
            assert page.evaluate("document.activeElement.tagName") == "BUTTON"
            page.get_by_role("button", name="My documents").click()
            page.locator("dialog .row").first.click()
            expect(page.locator("dialog .lines")).to_contain_text("paper")
            with page.expect_download() as original:
                page.get_by_role("link", name="Download original PDF").click()
            assert original.value.suggested_filename.endswith(".pdf")
            click("All documents")
            page.get_by_role("button", name="Close reader").click()
            expect(page.get_by_role("dialog")).to_have_count(0)
            page.locator("#ask").fill("How did the paper colour change?")
            click("Ask my records")
            ask()
            shot("answer")
            # Fixed bottom tabs must not hide keyboard focus, even when
            # Chrome scrolls only the caret into view in a multiline field.
            for width, height in [(360, 800), (390, 844), (375, 667)]:
                page.set_viewport_size({"width": width, "height": height})
                page.get_by_role("button", name="New question").focus()
                save = page.get_by_role("button", name="Save for my visit")
                # The number of citation buttons varies with the answer.
                for _ in range(24):
                    page.keyboard.press("Tab")
                    page.wait_for_function(
                        """() => {
                        const r = document.activeElement.getBoundingClientRect();
                        return r.top >= 0 && r.bottom <= document.querySelector('nav').getBoundingClientRect().top;
                    }""",
                        timeout=2000,
                    )
                    if save.evaluate("el => el === document.activeElement"):
                        break
                expect(save).to_be_focused()
                page.keyboard.press("Tab")
                expect(page.locator("#next-ask")).to_be_focused()
            page.set_viewport_size({"width": 1366, "height": 768})
            page.evaluate("window.scrollTo(0, 0)")
            page.locator(".citation").first.click()
            expect(page.locator("mark")).to_contain_text("paper")
            page.keyboard.press("Escape")
            expect(page.locator(".citation").first).to_be_focused()
            page.set_viewport_size({"width": 360, "height": 800})
            shot("mobile-answer")
            page.locator(".citation").first.click()
            expect(page.locator("mark")).to_be_visible()
            shot("source")
            page.go_back()
            click("My history")
            page.locator("#note").fill("I saved a green paper sample.")
            click("Save to My history")
            expect(page.get_by_text("Saved to My history.")).to_be_visible()
            click("Check my records again")
            ask()
            expect(page.locator(".pana-note")).to_contain_text(
                ["I saved a green paper sample."]
                + ["I put the paper samples in my drawer."]
            )
            page.locator("#suggest").fill("Can we check the paper order?")
            click("Save for my visit")
            expect(page.get_by_text("Saved to your Visit list.")).to_be_visible()
            click("Edit")
            page.locator("#note").fill("The new paper sample is blue.")
            click("Save changes")
            expect(page.get_by_text("Saved to My history.")).to_be_visible()
            shot("history")
            click("Visit list")
            expect(page.get_by_text("Review again")).to_be_visible()
            click("Check my records")
            ask()
            expect(page.get_by_text("The new paper sample is blue.")).to_be_visible()
            expect(page.get_by_text("I saved a green paper sample.")).to_have_count(0)
            click("Update reviewed question")
            expect(page.get_by_text("Saved to your Visit list.")).to_be_visible()
            page.reload()
            expect(page.get_by_text("Hello, Maya.")).to_be_visible()
            click("Visit list")
            expect(page.get_by_text("Review again")).to_have_count(0)
            expect(page.locator(".qtext")).to_have_text("Can we check the paper order?")
            click("Check sources again")
            ask()
            expect(page.locator("#suggest")).to_have_value(
                "Can we check the paper order?"
            )
            click("Visit list")
            page.locator("#custom").fill("Extra question")
            click("Save question")
            expect(page.locator(".qtext")).to_have_count(2)
            page.get_by_label("Discussed").first.click()
            expect(page.get_by_label("Discussed").first).to_be_checked()
            expect(page.get_by_text("Visit list updated.")).to_be_visible()
            page.get_by_label("Print", exact=True).first.uncheck()
            shot("visit")
            page.evaluate("window.print=()=>window.didPrint=true")
            click("Print my questions")
            assert page.evaluate("window.didPrint")
            page.emulate_media(media="print")
            assert (
                page.locator("body").inner_text().strip()
                == "Can we check the paper order?"
            )
            page.emulate_media(media="screen")
            click("My history")
            click("Delete")
            confirm = page.get_by_role("alertdialog")
            expect(confirm.get_by_role("button", name="Keep it")).to_be_focused()
            confirm.get_by_role("button", name="Delete").click()
            expect(page.get_by_text("Deleted.")).to_be_visible()
            click("Visit list")
            expect(page.get_by_text("Review again")).to_be_visible()
            click("Edit")
            page.locator("#custom").fill("Revised paper order?")
            click("Save changes")
            expect(page.locator(".qtext").first).to_have_text("Revised paper order?")
            click("Delete")
            confirm = page.get_by_role("alertdialog")
            expect(confirm.get_by_role("button", name="Keep it")).to_be_focused()
            confirm.get_by_role("button", name="Delete").click()
            expect(page.locator(".qtext")).to_have_count(1)
            click("My history")
            page.route(
                "**/api/history",
                lambda r: r.fulfill(status=409, json={"detail": "Fixture conflict"}),
            )
            page.locator("#note").fill("Unsaved paper draft")
            click("Save to My history")
            expect(page.get_by_role("alert")).to_contain_text("Fixture conflict")
            expect(page.locator("#note")).to_have_value("Unsaved paper draft")
            page.unroute("**/api/history")
            if args.real:
                page.reload()
                page.get_by_role("button", name="Ask", exact=True).click()
                page.locator("#ask").fill("What changed in my paper order?")
                click("Ask my records")
                deadline = time.monotonic() + 5
                while not LOCK.locked() and time.monotonic() < deadline:
                    page.wait_for_timeout(25)
                assert LOCK.locked()
                click("Stop waiting")
                expect(page.locator("#ask")).to_be_focused()
                assert LOCK.acquire(timeout=3), "Cancelled request retained the slot"
                LOCK.release()
                expect(page.locator("h1.message-user")).to_have_count(0)
                print("Cancelled active request and released selector lock", flush=True)
            assert not outside and not errors, (outside, errors)
            print(
                "Production journey OK. External attempts 0. Mode",
                "real" if args.real else "fixture double",
            )
            browser.close()
    finally:
        server.should_exit = True
        thread.join(10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--real", action="store_true")
    parser.add_argument(
        "--screens",
        action="store_true",
        help="Save fixture captures under test-results/screens/",
    )
    args = parser.parse_args()
    model = Model() if args.real else Double()
    try:
        if args.real:
            model.start()
            assert model.status() == "ready"
        with tempfile.TemporaryDirectory() as home:
            check(args, Path(home) / "fixture.db", model)
    finally:
        if args.real:
            model.stop()
