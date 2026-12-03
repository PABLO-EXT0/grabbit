"""The extension in a real, headless Firefox, handing downloads to the real app.

    uv run python -m tests.firefox_e2e

Uses a temporary HOME and profile and a local server only. Firefox is driven through its
built-in Marionette protocol, so nothing has to be downloaded or installed.
"""

import json
import os
import shutil
import signal
import socket
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from grabbit.host import host
from tests import media
from tests.conftest import MB, FileServer
from tests.e2e import check_mp4, isolate

ROOT = Path(__file__).parent.parent
ADDON = "grabbit-6e104b886eaf@grabbit.local"
UUID = "4f6c0a52-1111-4222-8333-944444444444"  # fixed, to know the popup's address
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"
PAGE = b"""<!doctype html><title>Holiday film</title>
<video src="/film.mp4" muted autoplay loop style="width:480px;height:270px"></video>
<a id="big" href="/big.iso">big</a> <a id="second" href="/second.iso">second</a>
<script>
  document.cookie = "session=firefox-secret";
  fetch("/plain/index.m3u8");
  fetch("/dash/manifest.mpd");
</script>
"""


class Marionette:
    def __init__(self, port: int):
        deadline = time.monotonic() + 60
        while True:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), timeout=60)
                self.stream = self.sock.makefile("rb")
                self._read()  # the greeting
                break
            except (OSError, ValueError):
                assert time.monotonic() < deadline, "Firefox did not open Marionette"
                time.sleep(0.2)
        self.id = 0

    def _read(self):
        size = b""
        while (char := self.stream.read(1)) != b":":
            if not char:
                raise ValueError("connection closed")
            size += char
        return json.loads(self.stream.read(int(size)))

    def __call__(self, name: str, **params):
        self.id += 1
        body = json.dumps([0, self.id, name, params]).encode()
        self.sock.sendall(str(len(body)).encode() + b":" + body)
        _, _, error, result = self._read()
        assert not error, f"{name}: {error.get('message')}"
        return result["value"] if isinstance(result, dict) and "value" in result else result

    def script(self, script: str, *args):
        """Run an async function body in the current tab or chrome window."""
        wrapped = (
            "const done = arguments[arguments.length - 1];"
            "const args = [...arguments].slice(0, -1);"
            f"(async (...args) => {{ {script} }})(...args)"
            ".then((v) => done([true, v]), (e) => done([false, String(e)]));"
        )
        reply = self("WebDriver:ExecuteAsyncScript", script=wrapped, args=list(args), sandbox=None)
        if reply is None:  # the page was replaced under the script
            return None
        ok, value = reply
        assert ok, value
        return value


def until(check, what: str, seconds: float = 45):
    deadline = time.monotonic() + seconds
    while not (value := check()):
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.2)
    return value


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def write_profile(profile: Path, port: int, downloads: Path) -> None:
    prefs = {
        "marionette.port": port,
        "extensions.webextensions.uuids": json.dumps({ADDON: UUID}),
        "browser.download.folderList": 2,
        "browser.download.dir": str(downloads),
        "browser.download.useDownloadDir": True,
        "browser.download.always_ask_before_handling_new_types": False,
        "browser.download.start_downloads_in_tmp_dir": False,
        "media.autoplay.default": 0,
        "browser.shell.checkDefaultBrowser": False,
        "browser.startup.homepage_override.mstone": "ignore",
        "datareporting.policy.dataSubmissionEnabled": False,
        "app.update.disabledForTesting": True,
        "app.normandy.enabled": False,
        "network.captive-portal-service.enabled": False,
        "network.connectivity-service.enabled": False,
        "services.settings.server": "data:,#remote-settings-dummy/v1",
    }
    profile.mkdir(parents=True)
    downloads.mkdir()
    lines = (f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in prefs.items())
    (profile / "user.js").write_text("".join(lines))


def open_extension_page(m: Marionette, url: str) -> None:
    """Load an extension page in the current tab; WebDriver:Navigate refuses to."""
    m("Marionette:SetContext", value="chrome")
    m.script(
        """
        const principal = Services.scriptSecurityManager.getSystemPrincipal();
        gBrowser.selectedTab = gBrowser.tabs.at(-1);
        gBrowser.selectedBrowser.loadURI(Services.io.newURI(args[0]), {
          triggeringPrincipal: principal,
        });
        """,
        url,
    )
    m("Marionette:SetContext", value="content")
    until(
        lambda: m.script("return document.readyState === 'complete' && location.href;") == url, url
    )


def check(m: Marionette, home: Path, server: FileServer) -> None:
    grabbed = home / "Downloads"  # the app's folder
    in_browser = home / "firefox-downloads"
    popup = f"moz-extension://{UUID}/popup.html"

    assert not (home / ".mozilla" / "native-messaging-hosts").exists()
    subprocess.run([ROOT / "scripts" / "install_host.sh"], check=True, stdout=subprocess.DEVNULL)
    m("Addon:Install", path=str(ROOT / "extension"), temporary=True)

    page_tab = m("WebDriver:GetWindowHandle")
    m("WebDriver:Navigate", url=server.url("page.html"))
    ext_tab = m("WebDriver:NewWindow", type="tab", focus=False)["handle"]
    m("WebDriver:SwitchToWindow", handle=ext_tab, focus=False)
    open_extension_page(m, popup)
    ping = m.script("return browser.runtime.sendNativeMessage('com.grabbit.host', {type:'ping'});")
    assert ping == {"ok": True}, ping
    print(f"ok  native host found via {home}/.mozilla/native-messaging-hosts")

    names = m.script(
        """
        for (;;) {
          const all = await browser.storage.session.get(null);
          const items = Object.values(all).flat();
          if (items.length >= 3) return items.map((i) => `${i.kind} ${new URL(i.url).pathname}`);
          await new Promise((r) => setTimeout(r, 200));
        }
        """
    )
    assert {"video /film.mp4", "hls /plain/index.m3u8", "dash /dash/manifest.mpd"} <= set(names)
    print(f"ok  detected: {', '.join(sorted(names))}")

    # The real toolbar button opens the real popup; its buttons are then reached as a view.
    m("Marionette:SetContext", value="chrome")
    m.script(
        """
        gBrowser.selectedTab = gBrowser.tabs[0]; // the popup lists the selected tab's media
        // New add-on buttons sit in the extensions panel: pin it to the toolbar, as a user can.
        CustomizableUI.addWidgetToArea(args[0], CustomizableUI.AREA_NAVBAR);
        const widget = document.getElementById(args[0]);
        (widget.querySelector(".unified-extensions-item-action-button") ?? widget).click();
        """,
        "grabbit-6e104b886eaf_grabbit_local-browser-action",
    )
    m("Marionette:SetContext", value="content")
    shown = m.script(
        """
        for (;;) {
          const view = browser.extension.getViews({ type: "popup" })[0];
          const rows = view?.document.querySelectorAll("#items li");
          if (rows?.length >= 3) {
            const replies = [];
            for (const li of view.document.querySelectorAll("#items li")) {
              const status = view.document.querySelector("#status");
              status.textContent = "";
              li.querySelector("button").click();
              while (!/^(ok|error)$/.test(status.className) || !status.textContent
                     || status.textContent.startsWith("Sending")) {
                await new Promise((r) => setTimeout(r, 100));
              }
              replies.push(status.textContent);
            }
            return replies;
          }
          await new Promise((r) => setTimeout(r, 200));
        }
        """
    )
    assert all(text.endswith("sent to Grabbit.") for text in shown), shown
    print(f"ok  popup buttons: {shown}")
    asked = m.script(
        """
        const view = browser.extension.getViews({ type: "popup" })[0];
        const status = view.document.querySelector("#status");
        status.textContent = "";
        view.document.querySelector("#playlist").click();
        while (!/^(ok|error)$/.test(status.className) || !status.textContent) {
          await new Promise((r) => setTimeout(r, 100));
        }
        return status.textContent;
        """
    )
    assert asked == "Choose the videos in Grabbit.", asked
    print(f"ok  popup playlist button: {asked}")
    until(lambda: len(list(grabbed.glob("*.mp4"))) == 3, "three videos from the popup")
    results = sorted(grabbed.glob("*.mp4"))
    streams = [p for p in results if p.read_bytes() != server.files["film.mp4"]]
    assert len(streams) == 2, results
    for path in results:
        check_mp4(path)
    print(f"ok  playable files: {[p.name for p in results]}")
    app_requests = [h for _, path, h in server.requests if path == "/film.mp4"]
    assert any("session=firefox-secret" in h.get("cookie", "") for h in app_requests)

    # The button the content script puts over the video, pressed with a real (trusted) click.
    m("WebDriver:SwitchToWindow", handle=page_tab, focus=True)
    before = set(grabbed.iterdir())

    def press_overlay():
        box = m.script(
            """
            const r = document.querySelector("video").getBoundingClientRect();
            const el = document.elementFromPoint(r.right - 40, r.top + 20);
            if (el.tagName !== "DIV") return null;
            return [Math.round(r.right - 40), Math.round(r.top + 22)];
            """
        )
        if not box:
            return False
        x, y = box
        pointer = [
            {"type": "pointerMove", "x": x, "y": y, "duration": 0},
            {"type": "pointerDown", "button": 0},
            {"type": "pointerUp", "button": 0},
        ]
        m(
            "WebDriver:PerformActions",
            actions=[{"type": "pointer", "id": "mouse", "actions": pointer}],
        )
        return True

    until(press_overlay, "the button over the video")
    until(lambda: set(grabbed.iterdir()) - before, "the download from the video button")
    print("ok  button over the video sends it to the app")

    # Taking over browser downloads, switched on in the popup page.
    m("WebDriver:SwitchToWindow", handle=ext_tab, focus=False)
    open_extension_page(m, popup)
    m.script(
        """
        const box = document.querySelector("#take-over");
        box.click();
        while (!(await browser.storage.local.get("takeOver")).takeOver) {
          await new Promise((r) => setTimeout(r, 50));
        }
        """
    )

    def click(link: str) -> None:
        m("WebDriver:SwitchToWindow", handle=page_tab, focus=True)
        element = m("WebDriver:FindElement", using="css selector", value=f"#{link}")
        m("WebDriver:ElementClick", id=element[ELEMENT])
        m("WebDriver:SwitchToWindow", handle=ext_tab, focus=False)

    def browser_download(name: str) -> dict | None:
        found = m.script("return browser.downloads.search({});")
        return next((d for d in found if d["url"].endswith(name)), None)

    click("big")
    taken = grabbed / "big.iso"
    state = until(
        lambda: (d := browser_download("big.iso")) and d["state"] != "in_progress" and d,
        "Firefox to give up its copy",
    )
    assert state["state"] == "interrupted", state
    until(taken.is_file, "the app's copy")
    assert taken.read_bytes() == server.files["big.iso"]
    until(lambda: not list(in_browser.iterdir()), "Firefox to remove its partial file", 10)
    print(f"ok  take over: app has {taken.name}, Firefox cancelled ({state.get('error')})")

    # With no host to talk to, the download must stay in Firefox and finish there.
    shutil.rmtree(home / ".mozilla" / "native-messaging-hosts")
    click("second")
    kept = in_browser / "second.iso"
    until(
        lambda: (d := browser_download("second.iso")) and d["state"] == "complete",
        "Firefox to finish the download it kept",
    )
    assert kept.read_bytes() == server.files["second.iso"]
    error = m.script("return (await browser.storage.local.get('takeOverError')).takeOverError;")
    assert "stayed in the browser" in error, error
    print(f"ok  failed take over keeps the download: {error}")


def run(home: Path) -> None:
    files = media.build(home / "fixtures")
    # detection ignores videos under 100 KiB, so this one is made at a higher bit rate
    media.ffmpeg(
        home / "film",
        *(*media.VIDEO, *media.AUDIO, *media.H264, "-qp", "0", *media.AAC, "film.mp4"),
    )
    big = os.urandom(12 * MB)
    files |= {
        "film.mp4": (home / "film" / "film.mp4").read_bytes(),
        "page.html": PAGE,
        "big.iso": big,
        "second.iso": big[::-1],
    }
    server = FileServer(files)
    server.types = {
        "page.html": "text/html",
        "film.mp4": "video/mp4",
        "plain/index.m3u8": "application/vnd.apple.mpegurl",
        "dash/manifest.mpd": "application/dash+xml",
    }
    server.dispositions = {n: f'attachment; filename="{n}"' for n in ("big.iso", "second.iso")}
    server.delay = 0.01  # slow enough that a download is still running when it is taken over
    threading.Thread(target=server.serve_forever, daemon=True).start()

    isolate(home)
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"  # to reach the toolbar button
    port = free_port()
    profile = home / ".config" / "mozilla" / "firefox" / "e2e"
    write_profile(profile, port, home / "firefox-downloads")
    log = (home / "firefox.log").open("wb")
    flags = ["--headless", "--marionette", "--no-remote"]
    firefox = subprocess.Popen(
        ["firefox", *flags, "--profile", str(profile)],
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    try:
        m = Marionette(port)
        session = m("WebDriver:NewSession")
        print(f"Firefox {session['capabilities']['browserVersion']}, HOME={home}")
        check(m, home, server)
    except BaseException:
        for path in (home / "data" / "logs" / "grabbit.log", home / "firefox.log"):
            if path.is_file():
                print(f"--- {path.name}\n{path.read_text(errors='replace')[-4000:]}")
        raise
    finally:
        os.killpg(firefox.pid, signal.SIGKILL)
        firefox.wait()
        stop_app()
        server.shutdown()


def stop_app() -> None:
    """The host started the app on its own: ask the socket who it is and end it."""
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.connect(str(host.socket_path()))
            size = struct.calcsize("3i")
            peer = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, size)
        os.kill(struct.unpack("3i", peer)[0], signal.SIGTERM)
    except OSError:
        return
    until(lambda: not host.socket_path().exists(), "the app to quit", 20)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="grabbit-ff-") as folder:
        run(Path(folder))
    print("firefox: all passed")
