"""Singapore prayer times: cache the timetable, publish to MQTT, serve a page."""
import json
import os
import re
import signal
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import paho.mqtt.client as mqtt

API = os.environ.get("API_BASE", "https://api.prayertimes.sg").rstrip("/")
DATA = Path(os.environ.get("DATA_DIR", "/data"))
PORT = int(os.environ.get("HTTP_PORT", "8099"))
INGRESS_ONLY = os.environ.get("ALLOW_ALL") != "1"
VERSION = "1.0.0"

SGT = timezone(timedelta(hours=8))  # Singapore has no daylight saving
SLOTS = ["subuh", "syuruk", "zohor", "asar", "maghrib", "isyak"]
PRAYERS = [s for s in SLOTS if s != "syuruk"]
REFRESH = 7 * 86400
RETRY = 900
RETRY_MISSING = 6 * 3600

BASE = "sg_prayer_times"
STATE, AVAIL = f"{BASE}/state", f"{BASE}/availability"
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

stop = threading.Event()


def log(msg):
    print(f"{datetime.now(SGT):%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def clean(raw, year):
    """Return {date: {hijri, times}} from an API year response; skip bad rows."""
    days = {}
    for row in raw.get("data") or []:
        try:
            day = date.fromisoformat(row["date"])
            times = {s: row["times"][s] for s in SLOTS}
        except (KeyError, TypeError, ValueError):
            continue
        ordered = list(times.values())
        if (
            day.year == year
            and all(isinstance(t, str) and TIME_RE.match(t) for t in ordered)
            and ordered == sorted(ordered)
        ):
            days[row["date"]] = {"hijri": row.get("hijri_date"), "times": times}
    return days


class Timetable:
    def __init__(self):
        self.years = {}
        self.fetched = {}
        self.next_try = {}
        DATA.mkdir(parents=True, exist_ok=True)
        for path in DATA.glob("year_*.json"):
            try:
                saved = json.loads(path.read_text())
                year = int(path.stem[5:])
                self.years[year] = saved["days"]
                self.fetched[year] = saved["fetched"]
            except (ValueError, KeyError, TypeError, OSError):
                log(f"Ignoring unreadable saved file {path.name}")

    def day(self, d):
        return self.years.get(d.year, {}).get(d.isoformat())

    def refresh(self, year):
        now = time.time()
        if now < self.next_try.get(year, 0):
            return
        if year in self.years and now - self.fetched[year] < REFRESH:
            return
        url = f"{API}/api/v1/prayer-times/year/{year}"
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": f"ha-sg-prayer-times/{VERSION}",
                },
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                days = clean(json.load(resp), year)
            if len(days) < len(self.years.get(year, {})) or not days:
                raise LookupError(f"only {len(days)} usable days returned")
        except urllib.error.HTTPError as err:
            wait = RETRY_MISSING if err.code in (400, 404) else RETRY
            self.next_try[year] = now + wait
            log(f"{year} timetable not available (HTTP {err.code}), retrying later")
            return
        except LookupError as err:
            self.next_try[year] = now + RETRY_MISSING
            log(f"{year} timetable not usable ({err}), retrying later")
            return
        except Exception as err:  # network or malformed reply: keep saved copy
            self.next_try[year] = now + RETRY
            log(f"Could not download {year} ({err}), retrying in {RETRY // 60} min")
            return
        tmp = DATA / f"year_{year}.tmp"
        tmp.write_text(json.dumps({"fetched": now, "days": days}))
        tmp.replace(DATA / f"year_{year}.json")
        self.years = {**self.years, year: days}
        self.fetched[year] = now
        log(f"Loaded {len(days)} days for {year}")


def at(d, hhmm):
    return datetime(d.year, d.month, d.day, int(hhmm[:2]), int(hhmm[3:]), tzinfo=SGT)


def twelve(hhmm):
    h = int(hhmm[:2])
    return f"{h % 12 or 12}:{hhmm[3:]} {'AM' if h < 12 else 'PM'}"


def snapshot(table, now):
    """Everything the sensors and page need, or None with no data for today."""
    today = now.date()
    entry = table.day(today)
    if not entry:
        return None
    upcoming = None
    for d in (today, today + timedelta(days=1)):
        for p in PRAYERS:
            e = table.day(d)
            if e and at(d, e["times"][p]) > now:
                upcoming = (p, at(d, e["times"][p]))
                break
        if upcoming:
            break
    last = today
    while table.day(last + timedelta(days=1)):
        last += timedelta(days=1)
    return {
        "date": today.isoformat(),
        "hijri": entry["hijri"],
        "times": {
            s: {
                "at": at(today, t).isoformat(),
                "time": t,
                "time_12h": twelve(t),
            }
            for s, t in entry["times"].items()
        },
        "next": upcoming[0].capitalize() if upcoming else None,
        "next_at": upcoming[1].isoformat() if upcoming else None,
        "data_until": last.isoformat(),
    }


def discovery():
    device = {
        "identifiers": [BASE],
        "name": "Singapore Prayer Times",
        "manufacturer": "MUIS timetable via prayertimes.sg",
        "sw_version": VERSION,
    }
    icons = {
        "subuh": "mdi:weather-sunset-up",
        "syuruk": "mdi:weather-sunny",
        "zohor": "mdi:white-balance-sunny",
        "asar": "mdi:weather-partly-cloudy",
        "maghrib": "mdi:weather-sunset-down",
        "isyak": "mdi:weather-night",
    }
    items = {}
    for s in SLOTS:
        items[s] = {
            "name": s.capitalize(),
            "device_class": "timestamp",
            "icon": icons[s],
            "value_template": f"{{{{ value_json.times.{s}.at }}}}",
            "json_attributes_topic": STATE,
            "json_attributes_template": (
                f"{{{{ {{'time': value_json.times.{s}.time, "
                f"'time_12h': value_json.times.{s}.time_12h}} | tojson }}}}"
            ),
        }
    items["next"] = {
        "name": "Next prayer",
        "icon": "mdi:mosque",
        "device_class": "enum",
        "options": [p.capitalize() for p in PRAYERS],
        "value_template": "{{ value_json.next }}",
    }
    items["next_time"] = {
        "name": "Next prayer time",
        "icon": "mdi:clock-outline",
        "device_class": "timestamp",
        "value_template": "{{ value_json.next_at }}",
    }
    items["hijri_date"] = {
        "name": "Hijri date",
        "icon": "mdi:calendar-star",
        "value_template": "{{ value_json.hijri }}",
    }
    items["data_until"] = {
        "name": "Data until",
        "icon": "mdi:calendar-end",
        "device_class": "date",
        "entity_category": "diagnostic",
        "value_template": "{{ value_json.data_until }}",
    }
    for key, cfg in items.items():
        cfg.update(
            unique_id=f"{BASE}_{key}",
            default_entity_id=f"sensor.sg_prayer_{key}",
            state_topic=STATE,
            availability_topic=AVAIL,
            device=device,
            origin={"name": "Singapore Prayer Times", "sw_version": VERSION},
        )
        yield f"homeassistant/sensor/{BASE}/{key}/config", cfg


def mqtt_settings():
    if os.environ.get("MQTT_HOST"):
        return {
            "host": os.environ["MQTT_HOST"],
            "port": int(os.environ.get("MQTT_PORT", "1883")),
        }
    req = urllib.request.Request(
        "http://supervisor/services/mqtt",
        headers={"Authorization": f"Bearer {os.environ['SUPERVISOR_TOKEN']}"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.load(resp)["data"]


class Publisher:
    def __init__(self):
        self.dirty = threading.Event()
        self.bad_login = threading.Event()
        self.last = None
        cfg = self.settings()
        try:  # paho-mqtt 2.x
            self.client = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION2, client_id=BASE
            )
        except AttributeError:  # paho-mqtt 1.x
            self.client = mqtt.Client(client_id=BASE)
        self.login(cfg)
        if cfg.get("ssl"):
            self.client.tls_set()
        self.client.will_set(AVAIL, "offline", qos=1, retain=True)
        self.client.on_connect = self.on_connect
        self.client.on_message = lambda *_: self.dirty.set()
        self.client.connect_async(cfg["host"], int(cfg["port"]), 60)
        self.client.loop_start()

    @staticmethod
    def settings():
        while not stop.is_set():
            try:
                return mqtt_settings()
            except Exception as err:
                log(f"Waiting for the MQTT broker details ({err})")
                stop.wait(15)
        raise SystemExit

    def login(self, cfg):
        if cfg.get("username"):
            self.client.username_pw_set(cfg["username"], cfg.get("password"))

    def on_connect(self, client, _userdata, _flags, rc, *_):
        if rc != 0:
            log(f"MQTT refused the connection: {rc}")
            self.bad_login.set()
            return
        log("Connected to MQTT")
        client.subscribe("homeassistant/status")
        self.dirty.set()

    def update(self, snap):
        if self.bad_login.is_set():
            self.bad_login.clear()
            self.login(self.settings())
        if not self.client.is_connected():
            return
        full = self.dirty.is_set()
        self.dirty.clear()
        if full:
            for topic, cfg in discovery():
                self.client.publish(topic, json.dumps(cfg), qos=1, retain=True)
        if full or snap != self.last:
            if snap:
                self.client.publish(STATE, json.dumps(snap), qos=1, retain=True)
            self.client.publish(
                AVAIL, "online" if snap else "offline", qos=1, retain=True
            )
            if snap != self.last:
                log(
                    f"Next prayer: {snap['next']} at {snap['next_at']}"
                    if snap
                    else "No timetable for today, sensors set to unavailable"
                )
            self.last = snap

    def close(self):
        if self.client.is_connected():
            try:
                self.client.publish(AVAIL, "offline", qos=1, retain=True)\
                    .wait_for_publish(3)
            except (RuntimeError, ValueError):
                pass
        self.client.disconnect()
        self.client.loop_stop()


def make_handler(table):
    page = (Path(__file__).parent / "index.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            # Home Assistant's ingress proxy is the only allowed visitor.
            if INGRESS_ONLY and self.client_address[0] != "172.30.32.2":
                return self.reply(403, b"Forbidden", "text/plain")
            url = urlparse(self.path)
            path = "/" + url.path.strip("/")
            if path == "/":
                return self.reply(200, page, "text/html; charset=utf-8")
            if path == "/api/now":
                now = datetime.now(SGT)
                body = {"now": now.isoformat(), "today": snapshot(table, now)}
                return self.json(body)
            if path == "/api/month":
                month = parse_qs(url.query).get("m", [""])[0]
                if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
                    return self.reply(400, b"Bad month", "text/plain")
                days = table.years.get(int(month[:4]), {})
                rows = [
                    {"date": k, **v}
                    for k, v in sorted(days.items())
                    if k.startswith(month)
                ]
                return self.json(rows)
            return self.reply(404, b"Not found", "text/plain")

        def json(self, body):
            self.reply(200, json.dumps(body).encode(), "application/json")

        def reply(self, code, body, kind):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    return Handler


def refresher(table):
    while not stop.is_set():
        year = datetime.now(SGT).year
        for y in (year, year + 1):
            try:
                table.refresh(y)
            except Exception as err:
                log(f"Refresh error for {y}: {err}")
        stop.wait(30)


def main():
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    table = Timetable()
    threading.Thread(target=refresher, args=(table,), daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), make_handler(table))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    publisher = Publisher()
    while not stop.is_set():
        publisher.update(snapshot(table, datetime.now(SGT)))
        stop.wait(1)
    publisher.close()
    log("Stopped")


if __name__ == "__main__":
    main()
