#!/usr/bin/env python3
"""
Three people use WhoKan in Chromium, against a throwaway database.

Starts the backend and the pages itself. Needs an empty database:

    DATABASE_URL=postgresql://... python tests/browser_test.py

Screenshots go to $SCREENSHOTS, if set. Exits with 1 if a check failed.
"""
import contextlib
import functools
import email
import email.policy
import http.server
import os
import re
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent / "whokan"
SITE = "http://127.0.0.1:18080"
API = "http://127.0.0.1:18000"
SCREENSHOTS = os.environ.get("SCREENSHOTS")
PASSWORD = "Passw0rd!x"
SCRIPT = '<img src=x onerror="window.pwned=1">'  # must be shown, never run
ENV = {
    **os.environ,
    "ENVIRONMENT": "production",  # migrations, and no example people
    "SECRET_KEY": "browser-test-0123456789-0123456789",
    "BACKEND_CORS_ORIGINS": f'["{SITE}"]',
    "SITE_URL": SITE,
    "MAIL_HOST": "127.0.0.1", "MAIL_PORT": "18025", "MAIL_TLS": "false",
    "MAIL_USERNAME": "site@example.com", "MAIL_PASSWORD": "x", "MAIL_TO_EXAMPLES": "true",
}
outbox = []
failed = []


def check(name, ok):
    print("  [PASS]" if ok else "  [FAIL]", name, flush=True)
    if not ok:
        failed.append(name)


class MailServer(socketserver.StreamRequestHandler):
    """Just enough SMTP to keep what the site sends in the outbox."""

    def handle(self):
        def say(line):
            self.wfile.write(line.encode() + b"\r\n")

        say("220 ready")
        for line in self.rfile:
            command = line[:4].upper()
            if command == b"EHLO":
                say("250-here\r\n250 AUTH PLAIN")
            elif command == b"AUTH":
                say("235 ok")
            elif command == b"DATA":
                say("354 go on")
                body = b"".join(iter(self.rfile.readline, b".\r\n"))
                outbox.append(email.message_from_bytes(body, policy=email.policy.default))
                say("250 ok")
            else:
                say("221 bye" if command == b"QUIT" else "250 ok")


def emailed_link(address, page):
    """The newest link to that page sent to this address."""
    for _ in range(50):
        for message in reversed(outbox):
            found = re.search(rf"{SITE}/{page}\.html#\S+", message.get_content())
            if message["To"] == address and found:
                return found.group()
        time.sleep(0.1)
    sys.exit(f"No email with a link to {page} came for {address}")


@contextlib.contextmanager
def running_site():
    class Pages(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    with tempfile.TemporaryDirectory() as folder:
        pages = Path(folder, "pages")
        shutil.copytree(ROOT / "frontend", pages)
        script = pages / "assets/js/api.js"
        script.write_text(script.read_text().replace("{{API_URL}}", f"{API}/api/v1"))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 18080), functools.partial(Pages, directory=pages))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        mail = socketserver.ThreadingTCPServer(("127.0.0.1", 18025), MailServer)
        threading.Thread(target=mail.serve_forever, daemon=True).start()
        backend = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--port", "18000", "--log-level", "warning"],
            cwd=ROOT / "backend", env=ENV)
        try:
            for _ in range(60):
                with contextlib.suppress(OSError):
                    urllib.request.urlopen(f"{API}/health")
                    break
                if backend.poll() is not None:
                    sys.exit("The backend didn't start")
                time.sleep(0.5)
            yield
        finally:
            backend.terminate()
            backend.wait()
            server.shutdown()
            mail.shutdown()


def visit(browser):
    errors = []

    def join(name, email):
        page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
        page.set_default_timeout(10000)
        page.on("pageerror", lambda error: errors.append(f"{email}: {error}"))
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto(f"{SITE}/register.html")
        for field, value in {"name": name, "email": email, "password": PASSWORD, "confirm-password": PASSWORD,
                             "title": "T" + SCRIPT, "company": "C" + SCRIPT}.items():
            page.fill(f"#{field}", value)
        if page.locator("input[type=checkbox]").count():
            page.locator("input[type=checkbox]").first.check()
        page.click("#register-button")
        page.wait_for_url(lambda url: "register" not in url)
        if "login" in page.url:
            page.fill("#email", email)
            page.fill("#password", PASSWORD)
            page.click("#login-button")
        page.wait_for_url("**/dashboard.html")
        return page

    def add_skill(page, name):
        page.goto(f"{SITE}/profile.html")
        page.fill("#skill-name", name)
        page.click("#add-skill-button")
        page.wait_for_selector(f"#skills-list >> text={name[:6]}")

    def picture(page, name):
        if SCREENSHOTS:
            page.wait_for_timeout(600)  # let animations finish
            page.screenshot(path=f"{SCREENSHOTS}/{name}.png", full_page=True)

    ann = join("Ann Lee" + SCRIPT, "ann@example.com")
    bob = join("Bob Ray", "bob@example.com")
    cat = join("Cat Fox", "cat@example.com")
    subprocess.run([sys.executable, "-m", "app.set_admin", "cat@example.com"],
                   cwd=ROOT / "backend", env=ENV, check=True, stdout=subprocess.DEVNULL)

    # Confirming an address: a reminder on every page until then
    ann.wait_for_selector("#confirm-email-bar")
    first = emailed_link("ann@example.com", "confirm")
    ann.click("#confirm-email-bar button")
    ann.wait_for_selector("#confirm-email-bar >> text=on its way")
    picture(ann, "confirm-bar")
    ann.goto(first)
    ann.wait_for_selector("text=is confirmed")
    picture(ann, "confirmed")
    ann.click("#continue-link")
    ann.wait_for_selector(".current-user-name:has-text('Ann')")
    check("a confirmed address isn't asked about", ann.locator("#confirm-email-bar").count() == 0)
    bob.goto(f"{SITE}/confirm.html#nonsense")
    bob.wait_for_selector("text=expired")
    check("a bad link confirms nothing", True)

    add_skill(ann, "Node.js" + SCRIPT)
    add_skill(bob, "K8s")
    add_skill(cat, "Kubernetes")
    check("the current page is marked", ann.locator(".nav-link[aria-current]:visible").inner_text() == "My Profile")

    # Discover: find someone, endorse them, ask them for help
    bob.goto(f"{SITE}/discover.html")
    bob.wait_for_selector("#search-results li")
    check("discover starts with everyone", bob.locator("#search-results > li").count() == 2)
    bob.fill("#search-term", "node js")
    bob.press("#search-term", "Enter")
    bob.wait_for_function("document.querySelectorAll('#search-results > li').length == 1")
    bob.click("[data-endorse]")
    bob.wait_for_selector("[data-endorse][aria-pressed=true]")
    check("a skill can be endorsed", bob.inner_text("[data-endorse]").strip() == "👍 1")
    picture(bob, "discover")
    bob.click(".request-help-button")
    bob.fill("#request-description", "Event loop " + SCRIPT)
    bob.click("#submit-request-button")
    bob.wait_for_selector("#help-request-modal", state="hidden")

    # The request goes to Ann alone, and confirming credits her
    for page in (ann, bob, cat):
        page.goto(f"{SITE}/dashboard.html")
        page.wait_for_selector("#help-requests-loading", state="hidden")
    check("only the colleague asked sees it",
          (ann.locator("[data-action=offer]").count(), cat.locator("[data-action=offer]").count()) == (1, 0))
    check("the requester sees who it waits for", "Waiting for Ann" in bob.inner_text("#my-requests-list"))
    ann.wait_for_selector("#notifications-count:not(.hidden)")
    ann.click("#notifications-button")
    ann.wait_for_selector("#notifications-panel a")
    news = ann.inner_text("#notifications-panel")
    check("the bell tells of both", "Bob Ray endorsed your Node.js" in news and "asked for your help" in news)
    ann.wait_for_selector("#notifications-count", state="hidden")
    picture(ann, "dashboard")
    ann.click("[data-action=offer]")
    ann.wait_for_selector("[data-action=withdraw]")
    check("offering credits nobody", ann.inner_text("#helped-count").strip() == "0")
    bob.reload()
    bob.click("[data-action=confirm]")
    bob.wait_for_selector("#my-requests-section", state="hidden")
    ann.reload()
    ann.wait_for_function("document.getElementById('helped-count').textContent.trim() == '1'")
    check("confirming credits the helper", ann.inner_text("#user-rank") == "Helper")

    # Ask everyone about a skill nobody has
    bob.goto(f"{SITE}/discover.html")
    bob.fill("#search-term", "Welding")
    bob.press("#search-term", "Enter")
    bob.wait_for_selector("#search-no-results:not(.hidden)")
    bob.click("#ask-anyone-button")
    check("the skill is filled in", bob.input_value("#skill-name") == "Welding")
    bob.fill("#request-description", "Any welders?")
    bob.click("#submit-request-button")
    bob.wait_for_selector("#help-request-modal", state="hidden")
    ann.reload()
    ann.wait_for_selector("[data-action=offer]")
    check("everyone sees it", "Welding" in ann.inner_text("#help-requests-list"))

    # Forum
    forum = bob.evaluate("api.getCurrentUser().then(u => `/forum.html?skill_id=${u.skills[0].id}&skill_name=K8s`)")
    bob.goto(SITE + forum)
    bob.click("#new-post-btn")
    bob.fill("#post-title", "Hi " + SCRIPT)
    bob.fill("#post-body", "@Cat Fox look")
    bob.click("#submit-post-btn")
    bob.wait_for_selector("#posts-list li")
    cat.goto(f"{SITE}/dashboard.html")
    cat.wait_for_selector("#notifications-count:not(.hidden)")
    cat.click("#notifications-button")
    cat.click("#notifications-panel a")
    cat.wait_for_selector("#post-detail:not(.hidden) #detail-title:not(:empty)")
    check("a mention links to the post", "look" in cat.inner_text("#detail-body"))
    check("admins may delete, not edit", cat.locator("#post-actions button").all_inner_texts() == ["Delete"])
    cat.fill("#comment-input", "first")
    cat.press("#comment-input", "Enter")
    cat.click("#comments-list [data-action=edit]")
    cat.fill(".edit-in-place textarea", "second " + SCRIPT)
    cat.click(".edit-in-place [type=submit]")
    cat.wait_for_selector("#comments-list >> text=second")
    check("a comment can be edited", "edited" in cat.inner_text("#comments-list"))
    bob.click("#posts-list li")
    bob.wait_for_selector("#comments-list li")
    check("others' comments can't", bob.locator("#comments-list button").count() == 0)
    bob.click("#post-actions [data-action=edit]")
    bob.fill("#post-title", "New title")
    bob.click("#submit-post-btn")
    bob.wait_for_function("document.getElementById('detail-title').textContent == 'New title'")
    check("a post can be edited", "edited" in bob.inner_text("#detail-meta"))
    picture(bob, "forum")

    # Chat
    for page in (bob, cat):
        page.goto(SITE + forum.replace("forum", "chat"))
        page.wait_for_function("document.getElementById('status-text').textContent == 'Connected'")

    def say(page, *messages):
        for message in messages:
            page.fill("#chat-input", message)
            page.click("#send-btn")

    say(bob, *(f"b{n}" for n in range(27)), "last")
    cat.wait_for_selector("text=last")
    bob.locator("[id^=message-]", has_text="last").locator("[data-action=edit]").click()
    bob.fill(".edit-in-place textarea", "changed " + SCRIPT)
    bob.click(".edit-in-place [type=submit]")
    cat.wait_for_selector("#messages-container >> text=changed")
    cat.locator("[id^=message-]", has_text="changed").locator("[data-action=delete]").click()
    bob.wait_for_function("!document.getElementById('messages-container').textContent.includes('changed')")
    check("the room sees edits and deletions", True)
    say(cat, *(f"c{n}" for n in range(27)))
    bob.wait_for_selector("text=c26")
    bob.reload()
    bob.click("#load-earlier-btn")
    bob.wait_for_selector("text=b0")
    shown = [text.split("\n")[-1] for text in bob.locator("[id^=message-]").all_inner_texts()]
    check("earlier messages load in order", shown == [f"b{n}" for n in range(27)] + [f"c{n}" for n in range(27)])

    # Admin
    bob.goto(f"{SITE}/admin.html")
    bob.wait_for_url("**/dashboard.html")
    check("only admins open the admin page", bob.locator(".admin-link:visible").count() == 0)
    cat.click(".admin-link:visible")
    cat.wait_for_selector("#admin-users li >> nth=2")
    cat.wait_for_selector("#merge-from option >> nth=3", state="attached")
    picture(cat, "admin")
    cat.select_option("#merge-from", label="K8s (1)")
    cat.select_option("#merge-into", label="Kubernetes (1)")
    cat.click("#merge-form button")
    cat.wait_for_function("[...document.querySelectorAll('#merge-into option')].some(o => o.text == 'Kubernetes (2)')")
    check("skills merge", cat.locator("#merge-into option", has_text="K8s").count() == 0)
    cat.locator("#admin-users li", has_text="Bob Ray").locator("[data-action=active]").click()
    cat.wait_for_selector("text=Bob Ray (suspended")
    bob.goto(f"{SITE}/dashboard.html")
    bob.wait_for_url("**/login.html")
    check("a suspended person is signed out", True)

    # A forgotten password
    ann.goto(f"{SITE}/profile.html")
    dan = browser.new_context(viewport={"width": 390, "height": 800}).new_page()
    dan.set_default_timeout(10000)
    dan.on("pageerror", lambda error: errors.append(f"reset: {error}"))
    dan.goto(f"{SITE}/login.html")
    dan.click("text=Forgot your password?")
    dan.fill("#email", "ann@example.com")
    picture(dan, "forgot")
    dan.click("#forgot-button")
    dan.wait_for_selector("#forgot-sent:not(.hidden)")
    dan.goto(emailed_link("ann@example.com", "reset"))
    dan.fill("#password", "Another1!x")
    dan.fill("#confirm-password", "different")
    dan.click("#reset-button")
    dan.wait_for_selector("text=do not match")
    dan.fill("#confirm-password", "Another1!x")
    picture(dan, "reset")
    check("the password page fits a phone", dan.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    dan.click("#reset-button")
    dan.wait_for_url("**/login.html")
    dan.fill("#email", "ann@example.com")
    dan.fill("#password", "Another1!x")
    dan.click("#login-button")
    dan.wait_for_url("**/dashboard.html")
    check("a forgotten password can be replaced", True)
    ann.reload()
    ann.wait_for_url("**/login.html")
    check("which signs out everyone who knew the old one", True)
    ann = dan
    ann.on("dialog", lambda dialog: dialog.accept())
    ann.set_viewport_size({"width": 1280, "height": 900})

    # Leaving
    ann.goto(f"{SITE}/profile.html")
    ann.fill("#delete-password", "wrong")
    ann.click("#delete-account-form button")
    ann.wait_for_selector("#delete-error:not(.hidden)")
    ann.fill("#delete-password", "Another1!x")
    ann.click("#delete-account-form button")
    ann.wait_for_url("**/login.html")
    cat.reload()
    cat.wait_for_selector("#admin-users li")
    check("an account can be deleted", cat.locator("#admin-users li").count() == 2)
    cat.set_viewport_size({"width": 390, "height": 800})
    for name in ("dashboard", "discover", "profile", "admin"):
        cat.goto(f"{SITE}/{name}.html")
        cat.wait_for_load_state("networkidle")
        check(f"{name} fits a phone", cat.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    picture(cat, "phone")
    check("planted scripts never ran", not any(page.evaluate("window.pwned") for page in (ann, bob, cat)))
    cat.click(".logout-button")
    cat.wait_for_url("**/login.html")
    check("signing out works", True)
    check(f"no script errors {errors or ''}", not errors)


if __name__ == "__main__":
    with running_site(), sync_playwright() as playwright:
        visit(playwright.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL")))
    sys.exit(f"Failed: {', '.join(failed)}" if failed else 0)
