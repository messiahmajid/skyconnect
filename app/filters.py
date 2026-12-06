import hashlib
from datetime import datetime, timedelta

from markupsafe import Markup

FMT = "%Y-%m-%dT%H:%M:%S"

AIRPORTS = {
    "MIA": "Miami", "ATL": "Atlanta", "DFW": "Dallas/Fort Worth", "JFK": "New York JFK",
    "SJU": "San Juan", "ORD": "Chicago O'Hare", "PAP": "Port-au-Prince", "BOS": "Boston",
    "BOG": "Bogotá", "LAX": "Los Angeles",
}
PLACES = {
    "MIA": "Miami, FL", "ATL": "Atlanta, GA", "DFW": "Dallas/Fort Worth, TX", "JFK": "New York, NY",
    "SJU": "San Juan, PR", "ORD": "Chicago, IL", "PAP": "Port-au-Prince, HT", "BOS": "Boston, MA",
    "BOG": "Bogotá, CO", "LAX": "Los Angeles, CA",
}
REASONS = {"WX": "Weather", "MX": "Aircraft maintenance", "CR": "Crew availability",
           "AT": "Air traffic control", "LA": "Late inbound aircraft"}


def _dt(v):
    return v if isinstance(v, datetime) else datetime.strptime(v, FMT)


def register_filters(app):
    @app.template_filter("hm")
    def hm(v):
        return _dt(v).strftime("%H:%M") if v else "—"

    @app.template_filter("day")
    def day(v):
        return _dt(v).strftime("%a %d %b").upper() if v else ""

    @app.template_filter("t12")
    def t12(v):
        if not v:
            return "—"
        d = _dt(v)
        return f"{d.hour % 12 or 12}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'}"

    @app.template_filter("longday")
    def longday(v):
        d = _dt(v)
        return f"{d:%A}, {d:%b} {d.day}"

    @app.template_filter("shortday")
    def shortday(v):
        d = _dt(v)
        return f"{d:%a}, {d:%b} {d.day}"

    @app.template_filter("place")
    def place(code):
        return PLACES.get(code, code)

    @app.template_filter("words")
    def words(m):
        m = abs(int(m))
        if m < 60:
            return f"{m} min"
        return f"{m // 60}h {m % 60:02d}m" if m % 60 else f"{m // 60}h"

    @app.template_filter("city")
    def city(code):
        return AIRPORTS.get(code, code)

    @app.template_filter("reason")
    def reason(code):
        return REASONS.get(code, code or "")

    @app.template_filter("mins")
    def mins(m):
        m = int(m)
        sign = "+" if m > 0 else "−" if m < 0 else ""
        m = abs(m)
        return f"{sign}{m // 60}h {m % 60:02d}m" if m >= 60 else f"{sign}{m}m"

    @app.template_filter("diffmin")
    def diffmin(a, b):
        return int((_dt(a) - _dt(b)).total_seconds() // 60)

    @app.template_filter("dur")
    def dur(a, b):
        m = int((_dt(b) - _dt(a)).total_seconds() // 60)
        return f"{m // 60}h {m % 60:02d}m"

    @app.template_filter("ago")
    def ago(v):
        s = int((datetime.now() - _dt(v)).total_seconds())
        if s < 60:
            return "just now"
        if s < 3600:
            return f"{s // 60} min ago"
        return f"{s // 3600} h ago"

    @app.template_filter("board12")
    def board12(v):
        return t12(_dt(v) - timedelta(minutes=35))

    @app.template_filter("boarding")
    def boarding(v):
        return (_dt(v) - timedelta(minutes=35)).strftime("%H:%M")

    @app.template_filter("barcode")
    def barcode(ref):
        # Decorative 2-D style barcode derived from the booking reference (not a real symbology).
        h = hashlib.sha256(str(ref).encode()).digest() * 8
        rects, x, i = [], 0, 0
        while x < 190:
            w = (h[i] % 3) + 1
            if h[i + 1] % 5:
                rects.append(f'<rect x="{x}" y="0" width="{w}" height="46"/>')
            x += w + (h[i + 2] % 2) + 1
            i += 3
        return Markup('<svg class="barcode" viewBox="0 0 190 46" preserveAspectRatio="none" role="img" '
                      f'aria-label="Barcode for {ref}">' + "".join(rects) + "</svg>")

    app.jinja_env.globals["REASONS"] = REASONS
