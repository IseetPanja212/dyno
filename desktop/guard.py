"""Safety for the window. The page inside it can call Python, so only the app's own page may ever be there."""
from __future__ import annotations

import os
from urllib.parse import urlsplit


def own_page(url: str, home: str) -> bool:
    """True for the app's own page (and the blank one the browser starts on)."""
    if url == "about:blank":
        return True
    a, b = urlsplit(url), urlsplit(home or "")
    if a.scheme == "file" or b.scheme == "file":  # every local file shares one "site", so the folder has to match
        return a.scheme == b.scheme and ".." not in a.path and a.path.rsplit("/", 1)[0] == b.path.rsplit("/", 1)[0]
    return bool(b.netloc) and (a.scheme, a.netloc) == (b.scheme, b.netloc)


def lock(window):
    """Refuses to leave the app's own page. Dropping a web link or an .html file on the window would otherwise
    open it there, and that page could then read and save files the way the app does."""
    def attach():
        def starting(_, args):
            if not own_page(str(args.Uri), window.real_url or ""):
                args.Cancel = True
        window.native.webview.NavigationStarting += starting
    if os.name == "nt":
        window.events.before_show += attach
    return window


def still_home(window) -> bool:
    """For the build check: tries to send the window to another page and says whether it stayed."""
    import time
    window.evaluate_js("setTimeout(() => { location.href = 'https://example.com/'; }, 0); 1")
    time.sleep(3)
    return own_page(str(window.evaluate_js("location.href")), window.real_url or "") and bool(window.evaluate_js("window.appReady === true"))


def explorer() -> str:
    """The real Explorer, by its full address. By name alone, Windows looks beside the app first, which is often the Downloads folder."""
    return os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "explorer.exe")
