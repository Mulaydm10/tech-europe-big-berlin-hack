"""Synthetic units and reservations, shaped like a short-stay operator's data.

Arbio provides no data for this track, so everything here is invented. Times are relative to
"now" so the demo always looks live.
"""
from __future__ import annotations

from datetime import datetime, timedelta


def _now() -> datetime:
    return datetime.now().replace(second=0, microsecond=0)


def build() -> tuple[dict, dict, dict]:
    import os
    from . import world
    if world.available() and os.environ.get("FIXFLOW_DATA", "arbio") == "arbio":
        return world.build()
    now = _now()
    buildings = {
        "B-KRZ": {"id": "B-KRZ", "name": "Kreuzberg Loft House", "city": "Berlin",
                  "address": "Oranienstr. 12, 10999 Berlin", "local_team": "Berlin Field Team"},
        "B-SCH": {"id": "B-SCH", "name": "Schwabing Residences", "city": "Munich",
                  "address": "Leopoldstr. 88, 80802 Munich", "local_team": "Munich Field Team"},
    }
    units = {
        "U-101": {"id": "U-101", "building_id": "B-KRZ", "name": "Loft 1.01", "floor": 1,
                  "wifi_ssid": "Arbio-Loft101", "wifi_password": "sunny-river-42",
                  "door": "Nuki smart lock, code sent in app", "door_code": "4821",
                  "heating": "Underfloor, thermostat by the entrance (Tado)",
                  "router_location": "white box on the shelf above the TV",
                  "boiler": "Vaillant combi boiler in the bathroom cupboard",
                  "breaker_box": "behind the kitchen door"},
        "U-102": {"id": "U-102", "building_id": "B-KRZ", "name": "Loft 1.02", "floor": 1,
                  "wifi_ssid": "Arbio-Loft102", "wifi_password": "quiet-maple-17",
                  "door": "Keypad", "door_code": "7302",
                  "heating": "Radiators, valves on each radiator",
                  "router_location": "hallway cabinet",
                  "boiler": "Building central heating",
                  "breaker_box": "hallway cabinet, left side"},
        "U-305": {"id": "U-305", "building_id": "B-SCH", "name": "Studio 3.05", "floor": 3,
                  "wifi_ssid": "Arbio-Studio305", "wifi_password": "blue-harbor-90",
                  "door": "Key box at entrance", "door_code": "1958",
                  "heating": "Radiators, wall thermostat in the living room",
                  "router_location": "under the desk",
                  "boiler": "Electric boiler above the washing machine",
                  "breaker_box": "next to the front door"},
    }
    reservations = {
        "R-5001": {"id": "R-5001", "unit_id": "U-101", "guest_name": "Sophie Laurent",
                   "guest_phone": "+33 6 12 34 56 78", "language": "en", "guests": 2,
                   "check_in": now - timedelta(days=1, hours=3), "check_out": now + timedelta(days=2, hours=-2),
                   "channel": "Airbnb", "notes": "Business trip, works from the apartment"},
        "R-5002": {"id": "R-5002", "unit_id": "U-101", "guest_name": "Jonas Weber",
                   "guest_phone": "+49 151 2345 6789", "language": "de", "guests": 3,
                   "check_in": now + timedelta(days=2, hours=4), "check_out": now + timedelta(days=6),
                   "channel": "Booking.com", "notes": "Family with a toddler"},
        "R-5003": {"id": "R-5003", "unit_id": "U-102", "guest_name": "Amir Haddad",
                   "guest_phone": "+44 7700 900123", "language": "en", "guests": 1,
                   "check_in": now - timedelta(hours=5), "check_out": now + timedelta(days=3),
                   "channel": "Direct", "notes": ""},
        "R-5004": {"id": "R-5004", "unit_id": "U-305", "guest_name": "Elena Rossi",
                   "guest_phone": "+39 345 678 9012", "language": "en", "guests": 2,
                   "check_in": now - timedelta(days=3), "check_out": now + timedelta(hours=20),
                   "channel": "Airbnb", "notes": "Late checkout requested before"},
    }
    return buildings, units, reservations


def arbio_mode() -> bool:
    import os
    from . import world
    return world.available() and os.environ.get("FIXFLOW_DATA", "arbio") == "arbio"


def next_check_in(reservations: dict, unit_id: str, after: datetime) -> dict | None:
    upcoming = [r for r in reservations.values() if r["unit_id"] == unit_id and r["check_in"] > after]
    return min(upcoming, key=lambda r: r["check_in"]) if upcoming else None
