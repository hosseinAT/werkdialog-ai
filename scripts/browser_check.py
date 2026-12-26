"""Local end-to-end UI test, including real OCR and synthetic microphone input."""

import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from playwright.sync_api import expect, sync_playwright


def check(url: str):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM") or None,
            args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 1010}, permissions=["microphone"])
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        el = page.locator
        expect(el("#health")).to_contain_text("18 Artikel")
        expect(el("#messages")).to_contain_text("Prüfservice")
        if os.getenv("SCREENSHOTS"):
            page.screenshot(path="runtime/service.png", full_page=True)
        el("#scan").click()
        expect(el("#scanResult")).to_contain_text("AOI-02")
        el("#scanResult button").click()
        expect(el("#place")).to_contain_text("AOI-02")
        el("#station").select_option("AOI-01")
        expect(el("#place")).to_contain_text("AOI-01")
        el("#quick button").first.click()
        expect(el("#text")).to_have_value("Die Beleuchtung ist ausgefallen.", timeout=45000)
        el("#send button").click()
        expect(el("#source")).to_contain_text("OPT-12", timeout=12000)
        if os.getenv("SCREENSHOTS"):
            page.screenshot(path="runtime/confirm.png", full_page=True)
        el("#hear").click()
        expect(el("#mode")).to_have_text("Wiedergabe", timeout=10000)
        el("#quick button").first.click()
        expect(el("#phase")).to_have_text("Erstellt")
        number = el("#issueNo").inner_text()
        el("#quick button").click()
        row = el("#queue tr").filter(has_text=number)
        row.get_by_role("button", name="Übernehmen").click()
        row.get_by_role("button", name="Abschließen").click()
        expect(row).to_contain_text("Erledigt")
        el('[data-page="search"]').click()
        expect(el("#hits")).to_contain_text("OPT-11")
        el("#method").select_option("text")
        el("#find button").click()
        expect(el("#hits")).to_contain_text("Vektorrang –")
        el('[data-page="results"]').click()
        expect(el("#transcripts tr")).to_have_count(13)
        el("#searchReport").select_option("challenge")
        expect(el("#gateInfo")).to_contain_text("11 von 18")
        el("#asrReport").select_option("speech-small")
        expect(el("#speechStats")).to_contain_text("10 / 10")
        el('[data-page="desk"]').click()
        el("#restart").click()
        expect(el("#phase")).to_have_text("Aufnahme")
        el("#listen").click()
        expect(el("#micText")).to_have_text("Stoppen")
        page.wait_for_timeout(650)
        with page.expect_response("**/v1/speech", timeout=25000) as speech:
            el("#listen").click()
        assert speech.value.status == 200
        expect(el("#micText")).to_have_text("Aufnahme starten")
        page.set_viewport_size({"width": 390, "height": 840})
        assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
        assert not errors, errors
        browser.close()


def main():
    port = os.getenv("CHECK_PORT", "18067")
    url = "http://127.0.0.1:" + port
    Path("runtime").mkdir(exist_ok=True)
    proc = subprocess.Popen([sys.executable, "-m", "werkdialog", "serve", "--port", port])
    try:
        direct = build_opener(ProxyHandler({}))
        for _ in range(120):
            if proc.poll() is not None:
                raise RuntimeError("Server exited")
            try:
                with direct.open(url + "/healthz", timeout=1):
                    break
            except OSError:
                time.sleep(0.15)
        else:
            raise TimeoutError("Server unavailable")
        check(url)
        print("Browser workflow passed")
    finally:
        proc.terminate()
        proc.wait(timeout=12)


if __name__ == "__main__":
    main()
