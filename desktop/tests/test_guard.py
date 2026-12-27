"""The window must never show anyone else's page, because its page can call Python."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import guard  # noqa: E402



class Window(unittest.TestCase):
    def test_only_our_own_page_may_open(self):
        home = "http://127.0.0.1:43210/index.html"
        for ok in (home, home + "?sample", "about:blank"):
            self.assertTrue(guard.own_page(ok, home), ok)
        for bad in ("https://example.com/", "http://127.0.0.1:9999/", "http://127.0.0.1:43210.evil.com/", "file:///C:/Users/me/Downloads/x.html",
                    "http://127.0.0.1:43210@evil.com/", "data:text/html,hi", "javascript:1"):
            self.assertFalse(guard.own_page(bad, home), bad)
            self.assertFalse(guard.own_page(bad, ""), bad)
        self.assertFalse(guard.own_page("file:///C:/x/evil.html", "file:///C:/app/ui/index.html"))

    def test_explorer_is_named_in_full(self):
        self.assertTrue(guard.explorer().lower().endswith("explorer.exe") and len(guard.explorer()) > 15)

    def test_page_rules(self):
        html = (Path(guard.__file__).parent / "ui" / "index.html").read_text(encoding="utf-8")
        # pywebview joins the page to Python with new Function() and eval(). Without 'unsafe-eval' every button goes dead.
        self.assertIn("default-src 'none'; script-src 'self' 'unsafe-eval';", html)


if __name__ == "__main__":
    unittest.main()
