"""Vercel catch-all adapter for the standard-library HTTP handler."""
from urllib.parse import parse_qs, urlsplit

from server import Handler as BaseHandler


class handler(BaseHandler):
    """Route /api/* rewrites back through the existing API handler."""

    def parse_request(self):
        ok = super().parse_request()
        if not ok:
            return False
        parsed = urlsplit(self.path)
        if parsed.path == "/api/index":
            route = parse_qs(parsed.query).get("__route", [""])[0].strip("/")
            self.path = "/api/" + route
        return True
