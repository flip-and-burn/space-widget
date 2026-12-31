#!/usr/bin/env python3
"""A cockpit panel from the Rocinante, across the top of the desktop, behind your windows.

  tools-widget.py                 show it (it closes with --quit)
  tools-widget.py --city "NAME"   choose the city for the weather and sky
  tools-widget.py --quit          close it
  tools-widget.py --picture FILE  save a sample picture of it, made-up numbers

Shows the time, weather, processor, memory, disk, battery, network speed and
music, with four blank buttons to fill in. It never opens your files. Click a
blank button to choose what it opens, and right-click it to change that later.
The clock is real: the Rocinante is the second hand, the blue planet is the
minute hand and the ringed planet is the hour hand. The ship burns for half of
each minute, flips, then brakes for the other half.
The solar system, moon and night sky are real too, worked out on this computer
by sky.py from the city you set. Only the Ring near Uranus is made up.
The four switches under the clock change the colors. Blue threads creep in from
the edges while the processor is working hard.
Only the weather uses the internet: it sends the city's rough position to
open-meteo.com every half hour. With no city chosen, it sends nothing.

Needs these once:  sudo apt install gir1.2-gtklayershell-0.1 python3-gi-cairo
"""
import argparse
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import cairo

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import backup_reminder  # noqa: E402
import sky  # noqa: E402
import tools  # noqa: E402

APP_ID = "local.space.ToolsWidget"

# ---- Change the look here ----
SHARE = 0.45                    # how much of the screen's height it fills
BEATS = 8                       # movements per second, like a mechanical watch
STARS = 1500
NEBULA = 55                     # a different number makes different clouds
WHITE = (0.88, 0.98, 1.0)
PROTO = (0.25, 0.72, 1.0)       # the protomolecule and the Ring
ENGINE = (0.45, 0.80, 1.0)      # the ship's drive plume
# Each theme: main color, four partners, one for small words, the sky, and warnings,
# which always stand out from the rest.
THEMES = {
    "Deep space": {"CYAN": (0.35, 0.88, 1.0), "BLUE": (0.42, 0.62, 1.0),
                   "VIOLET": (0.70, 0.54, 1.0),
                   "GOLD": (1.0, 0.82, 0.50), "LILAC": (0.72, 0.77, 0.96),
                   "BACK": (0.015, 0.02, 0.075), "AMBER": (1.0, 0.62, 0.15)},
    "Earth": {"CYAN": (0.45, 0.82, 1.0), "BLUE": (0.30, 0.58, 1.0),
              "VIOLET": (0.40, 0.66, 1.0),
              "GOLD": (1.0, 0.90, 0.66), "LILAC": (0.76, 0.88, 1.0),
              "BACK": (0.005, 0.03, 0.09), "AMBER": (1.0, 0.62, 0.15)},
    "Mars": {"CYAN": (1.0, 0.58, 0.44), "BLUE": (1.0, 0.50, 0.42),
             "VIOLET": (1.0, 0.54, 0.52),
             "GOLD": (1.0, 0.78, 0.55), "LILAC": (1.0, 0.82, 0.76),
             "BACK": (0.07, 0.016, 0.02), "AMBER": (1.0, 0.92, 0.20)},
    "Belt": {"CYAN": (1.0, 0.77, 0.34), "BLUE": (0.92, 0.60, 0.24),
             "VIOLET": (0.95, 0.64, 0.36),
             "GOLD": (1.0, 0.86, 0.52), "LILAC": (1.0, 0.89, 0.70),
             "BACK": (0.055, 0.035, 0.012), "AMBER": (1.0, 0.33, 0.28)},
}
THEME_FILE = Path.home() / ".config/tools-widget-theme"
SOLID = 0.28                    # background: 0 is clear, 1 is solid
CLOUDS = 0.5                    # how strongly the nebula shows
FONT = "Fira Sans"
NARROW = "Fira Sans Condensed"
LABEL_FONT = "Fira Sans Condensed Medium"
THIN = "Fira Sans Light"        # for the biggest numbers
WIDE_FONT = "Noto Sans CJK JP"  # for song titles in Japanese, Chinese or Korean

FADE = 150                      # how softly the background fades out at the bottom

# The layout is in units that arrange() scales to fit the screen. It's a row of
# columns: clock, computer, weather and moon, sky and events, solar system. The
# top is left clear for the desktop's own panel. The sky column takes any spare width.
HEIGHT = 616
DIAL_X, DIAL_Y = 236, 281
DIAL_REACH = 228                # everything that moves stays this close to its middle
DIAL = DIAL_X - DIAL_REACH, DIAL_Y - DIAL_REACH, 2 * DIAL_REACH, 2 * DIAL_REACH
LEFT, ROOM = 474, 360           # the computer column: where it starts, and its width
GAUGE_Y, NET_Y, MUSIC_Y, BUTTON_Y = 141, 244, 300, 398
DAYS_X, DAYS_Y, DAY_WIDTH = 864, 76, 84
METERS = LEFT - 8, 58, ROOM + 16, 228       # what's redrawn every second: gauges and network
MOON_Y = 295                    # the middle of the moon
NOTES_Y = 395
SKY_X, SKY_Y = 1230, 76
EVENTS_Y = 308
SYSTEM_Y = 281
TABLE_Y = 528                   # message and flight times, and the color switches


def arrange(width, height):
    """Fit the layout to a screen this size."""
    global SIZE, WIDTH, SYSTEM_X, MAP, GAPS
    SIZE = min(height * SHARE / HEIGHT, width / 2010)
    WIDTH = width / SIZE
    SYSTEM_X = WIDTH - DIAL_X       # mirrors the clock
    # The picture of the sky: left, top, width, height
    MAP = SKY_X, SKY_Y + 16, WIDTH - 480 - SKY_X, 130
    # The middle of each space between columns
    GAPS = LEFT - 6, DAYS_X - 15, SKY_X - 15, WIDTH - 472


arrange(1920, 1200)


def use_theme(name):
    """Switch every color at once."""
    global THEME
    THEME = name if name in THEMES else "Deep space"
    globals().update(THEMES[THEME])


use_theme("Deep space")

WEATHER = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog",
           51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 56: "Icy drizzle", 57: "Icy drizzle",
           61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Icy rain", 67: "Icy rain",
           71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow", 80: "Showers",
           81: "Showers", 82: "Heavy showers", 85: "Snow showers", 86: "Snow showers",
           95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm"}


# ---------- Reading the numbers ----------

def speed(n):
    for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
        if n < 1000 or unit == "GB/s":
            return f"{n:.0f} {unit}" if unit in ("B/s", "KB/s") else f"{n:.1f} {unit}"
        n /= 1000


class Sensors:
    """Processor, memory, disk, battery and network, straight from the system."""

    def __init__(self):
        self.cpu_before = self.cpu_times()
        self.net_before = (time.monotonic(), *self.net_bytes())

    @staticmethod
    def cpu_times():
        with open("/proc/stat") as f:
            n = [int(x) for x in f.readline().split()[1:9]]
        return sum(n), n[3] + n[4]

    @staticmethod
    def net_bytes():
        # Real network hardware only, so a VPN's traffic isn't counted twice.
        down = up = 0
        for device in Path("/sys/class/net").glob("*/device"):
            try:
                stats = device.parent / "statistics"
                down += int((stats / "rx_bytes").read_text())
                up += int((stats / "tx_bytes").read_text())
            except (OSError, ValueError):
                pass
        return down, up

    def read(self):
        total, idle = self.cpu_times()
        spent = total - self.cpu_before[0]
        cpu = 1 - (idle - self.cpu_before[1]) / spent if spent else 0
        self.cpu_before = total, idle

        with open("/proc/meminfo") as f:
            memory = {line.split(":")[0]: int(line.split()[1]) for line in f}
        disk = shutil.disk_usage("/home")

        now, down, up = time.monotonic(), *self.net_bytes()
        then, down_before, up_before = self.net_before
        gap = max(now - then, 0.001)
        self.net_before = now, down, up

        battery = charging = None
        for folder in sorted(Path("/sys/class/power_supply").glob("BAT*")):
            try:
                battery = int((folder / "capacity").read_text()) / 100
                charging = (folder / "status").read_text().strip() == "Charging"
                break
            except (OSError, ValueError):
                pass

        drives = []
        with open("/proc/mounts") as f:
            for line in f:
                where = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), line.split()[1])
                if where.startswith(("/media/", "/run/media/")):
                    drives.append(Path(where).name)
        return {"cpu": min(max(cpu, 0), 1),
                "memory": 1 - memory["MemAvailable"] / memory["MemTotal"],
                "disk": (disk.total - disk.free) / disk.total, "free": disk.free,
                "battery": battery, "charging": charging, "drives": drives,
                "down": max(down - down_before, 0) / gap, "up": max(up - up_before, 0) / gap}


def fetch(url, **query):
    request = urllib.request.Request(f"{url}?{urllib.parse.urlencode(query)}",
                                     headers={"User-Agent": "desktop-widget"})
    with urllib.request.urlopen(request, timeout=15) as answer:
        return json.load(answer)


def settings():
    try:
        return json.loads(sky.SETTINGS.read_text())
    except (OSError, ValueError):
        return {}


def get_weather():
    place = settings()
    if "latitude" not in place:
        return {"text": "No city set"}
    found = fetch("https://api.open-meteo.com/v1/forecast", latitude=place["latitude"],
                  longitude=place["longitude"], current="temperature_2m,weather_code",
                  daily="weather_code,temperature_2m_max,temperature_2m_min,"
                        "precipitation_probability_max",
                  hourly="cloud_cover,is_day", forecast_days=4, timezone="auto",
                  timeformat="unixtime", temperature_unit=place["unit"])
    now, daily, hourly = found["current"], found["daily"], found["hourly"]
    days = [{"time": t, "code": code, "high": high, "low": low, "rain": rain}
            for t, code, high, low, rain in zip(
                daily["time"], daily["weather_code"], daily["temperature_2m_max"],
                daily["temperature_2m_min"], daily["precipitation_probability_max"])]
    return {"degrees": f"{now['temperature_2m']:.0f}°",
            "text": WEATHER.get(now["weather_code"], ""), "days": days,
            "clouds": night_clouds(hourly, time.time())}


def night_clouds(hourly, now):
    """Average cloud cover for tonight, or for what's left of it."""
    night = []
    for t, cover, day in zip(hourly["time"], hourly["cloud_cover"], hourly["is_day"]):
        if t < now - 3600 or cover is None:
            continue
        if not day:
            night.append(cover)
        elif night:
            break
    return sum(night) / len(night) if night else None


def choose_city(name):
    found = fetch("https://geocoding-api.open-meteo.com/v1/search", name=name, count=8)
    found = found.get("results") or []
    if not found:
        sys.exit("No city by that name. Try just the city, without the state.")
    for n, city in enumerate(found, 1):
        print(f"  {n}. " + ", ".join(filter(None, (city["name"], city.get("admin1"),
                                                   city.get("country")))))
    answer = input("Which number? ").strip()
    if not answer.isdecimal() or not 1 <= int(answer) <= len(found):
        sys.exit("Nothing picked.")
    city = found[int(answer) - 1]
    sky.SETTINGS.parent.mkdir(exist_ok=True)
    # One decimal place is about 7 miles: enough for weather, vague about where you are.
    sky.SETTINGS.write_text(json.dumps({
        "city": city["name"], "latitude": round(city["latitude"], 1),
        "longitude": round(city["longitude"], 1),
        "unit": "fahrenheit" if city.get("country_code") == "US" else "celsius"}))
    print(f"Saved. The weather is now for {city['name']}.")


# ---------- Drawing: shared tools ----------

def mix(a, b, amount):
    return tuple(p + (q - p) * amount for p, q in zip(a, b))


def clock(moment):
    """Hours, minutes and seconds with fractions, so nothing jumps."""
    now = time.localtime(moment)
    second = now.tm_sec + moment % 1
    minute = now.tm_min + second / 60
    return now.tm_hour % 12 + minute / 60, minute, second


class Brush:
    """The shared drawing tools. Everything on the panel is made with these."""

    def __init__(self, c, state):
        self.c = c
        self.s = state
        self.spots = []         # (x, y, width, height, action), for clicks

    def color(self, rgb, alpha=1.0):
        self.c.set_source_rgba(*rgb, alpha)

    def glow(self, width, rgb, alpha=1.0):
        """Stroke the current path with a soft halo around it."""
        for extra, strength in ((9, 0.07), (5, 0.13), (2, 0.22)):
            self.c.set_line_width(width + extra)
            self.color(rgb, strength * alpha)
            self.c.stroke_preserve()
        self.c.set_line_width(width)
        self.color(rgb, alpha)
        self.c.stroke()

    def arc(self, x, y, r, start, end):
        self.c.new_path()
        self.c.arc(x, y, r, math.radians(start), math.radians(end))

    def text(self, words, x, y, size, rgb=WHITE, alpha=1.0, bold=False, align=0.5, room=None,
             font=FONT):
        """Write a line of text and return its width. Align: 0 left, 0.5 middle, 1 right."""
        if max(words, default="") > "\u2e80":       # where the East Asian letters start
            font = WIDE_FONT
        self.c.select_font_face(font, cairo.FONT_SLANT_NORMAL,
                                cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        self.c.set_font_size(size)
        if room and self.c.text_extents(words).x_advance > room:
            while words and self.c.text_extents(words + "…").x_advance > room:
                words = words[:-1]
            words = words.rstrip() + "…"
        width = self.c.text_extents(words).x_advance
        self.shadow([(words, x - width * align)], y)
        self.c.move_to(x - width * align, y)
        self.color(rgb, alpha)
        self.c.show_text(words)
        return width

    def shadow(self, pieces, y):
        """A soft dark edge behind some words, so they're easy to read over any wallpaper.

        It's faint copies of the words, stamped in a circle around them. Tracing each letter
        would look the same but take far longer.
        """
        for far, strength in ((2.6, 0.10), (1.2, 0.20)):
            self.color(mix(BACK, (0, 0, 0), 0.5), strength)
            for n in range(8):
                dx, dy = far * math.cos(n * math.pi / 4), far * math.sin(n * math.pi / 4)
                for words, x in pieces:
                    self.c.move_to(x + dx, y + dy)
                    self.c.show_text(words)

    def words_width(self, words, size, font=LABEL_FONT):
        self.c.select_font_face(font, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        self.c.set_font_size(size)
        return self.c.text_extents(words).x_advance

    def label(self, words, x, y, rgb=None, alpha=1.0, align=0, size=13):
        """Small spaced capitals, for naming things. Returns the width."""
        self.c.select_font_face(LABEL_FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        self.c.set_font_size(size)
        words, gap = words.upper(), size * 0.09
        steps = [self.c.text_extents(letter).x_advance + gap for letter in words]
        width = sum(steps) - gap
        x -= width * align
        letters = [(letter, x + sum(steps[:n])) for n, letter in enumerate(words)]
        if rgb != BACK:         # dark words sit on a bright tag, so they don't need it
            self.shadow(letters, y)
        self.color(rgb or LILAC, alpha)
        for letter, at in letters:
            self.c.move_to(at, y)
            self.c.show_text(letter)
        return width

    def heading(self, words, x, y, width):
        """A label with a thin line running on from it, ending in an angled cut."""
        used = self.label(words, x, y, WHITE)
        self.c.new_path()
        self.c.move_to(x + used + 12, y - 4.5)
        self.c.line_to(x + width - 7, y - 4.5)
        self.c.line_to(x + width, y + 2.5)
        self.c.set_line_width(1)
        self.color(CYAN, 0.45)
        self.c.stroke()

    def brackets(self, x, y, w, h, size=9, rgb=None, alpha=0.8):
        """Angled corners at the top left and bottom right, like a targeting frame."""
        self.c.new_path()
        for left, top, way in ((x, y, 1), (x + w, y + h, -1)):
            self.c.move_to(left, top + way * size * 2.2)
            self.c.line_to(left, top + way * size)
            self.c.line_to(left + way * size, top)
            self.c.line_to(left + way * size * 2.2, top)
        self.c.set_line_width(1.4)
        self.color(rgb or CYAN, alpha)
        self.c.stroke()

    def arrow(self, x, y, up, rgb, size=12):
        """A small triangle standing on the line y."""
        base, tip = (y, y - size * 0.75) if up else (y - size * 0.75, y)
        self.c.new_path()
        self.c.move_to(x, base)
        self.c.line_to(x + size, base)
        self.c.line_to(x + size / 2, tip)
        self.c.close_path()
        self.color(rgb)
        self.c.fill()

    def cut_box(self, x, y, w, h, cut):
        """A box with two corners sliced off."""
        self.c.new_path()
        for px, py in ((x + cut, y), (x + w, y), (x + w, y + h - cut), (x + w - cut, y + h),
                       (x, y + h), (x, y + cut)):
            self.c.line_to(px, py)
        self.c.close_path()

    def disc(self, x, y, r, rgb, alpha=1.0):
        self.c.new_path()
        self.c.arc(x, y, r, 0, 2 * math.pi)
        self.color(rgb, alpha)
        self.c.fill()

    def halo(self, x, y, r, rgb, alpha):
        light = cairo.RadialGradient(x, y, 0, x, y, r)
        light.add_color_stop_rgba(0, *rgb, alpha)
        light.add_color_stop_rgba(1, *rgb, 0)
        self.c.new_path()
        self.c.arc(x, y, r, 0, 2 * math.pi)
        self.c.set_source(light)
        self.c.fill()

    def planet(self, x, y, r, bright, dark):
        """A ball lit from the upper left."""
        self.halo(x, y, r * 2.4, bright, 0.45)
        ball = cairo.RadialGradient(x - r * 0.4, y - r * 0.4, r * 0.1, x, y, r * 1.1)
        ball.add_color_stop_rgb(0, *mix(bright, WHITE, 0.6))
        ball.add_color_stop_rgb(0.45, *bright)
        ball.add_color_stop_rgb(1, *dark)
        self.c.new_path()
        self.c.arc(x, y, r, 0, 2 * math.pi)
        self.c.set_source(ball)
        self.c.fill()


# ---------- Drawing: deep space, behind everything ----------

def blow_up(c, picture, scale):
    """Add a small picture at many times its size, blurred so its dots don't show."""
    c.save()
    c.scale(scale, scale)
    c.set_operator(cairo.OPERATOR_ADD)
    # Four copies, each a little to one side, round off the corners between the dots.
    for dx, dy in ((0, 0), (0.5, 0), (0, 0.5), (0.5, 0.5)):
        c.set_source_surface(picture, dx - 0.75, dy - 0.75)
        c.get_source().set_extend(cairo.EXTEND_PAD)
        c.paint_with_alpha(0.25)
    c.restore()


def noise(width, height, across, chance):
    """A smooth random picture, one byte for each dot, made from random grays blown up."""
    down = across * height // width + 3
    row = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_A8, across)
    grays = bytearray(chance.randbytes(row * down))
    small = cairo.ImageSurface.create_for_data(grays, cairo.FORMAT_A8, across, down)
    big = cairo.ImageSurface(cairo.FORMAT_A8, width, height)
    blow_up(cairo.Context(big), small, width / (across - 2))
    big.flush()
    return bytes(big.get_data())


def openness(x, y):
    """How free of words a place is: 0 behind the time, 1 in the open."""
    clock, system = math.hypot(x - DIAL_X, y - DIAL_Y), math.hypot(x - SYSTEM_X, y - SYSTEM_Y)
    if clock < 125 or y > 575:
        return 0
    if min(clock, system) < DIAL_REACH or y > 540:
        return 0.35
    if y > 58 and LEFT - 12 < x < WIDTH - 480 and min(abs(x - gap) for gap in GAPS) > 12:
        return 0.2
    return 1


def tendrils():
    """Winding, branching threads from the edges: (when each part starts and ends, x, y, x, y)."""
    chance, lines = random.Random(3), []
    growing = [(side, chance.uniform(20, HEIGHT - 50), way, 0, 0)
               for side, way in ((0, 0), (WIDTH, math.pi)) for _ in range(11)]
    growing += [(chance.choice(GAPS) + chance.gauss(0, 25), 0, math.pi / 2, 0, 0)
                for _ in range(16)]
    growing += [(chance.uniform(0, WIDTH), 0, math.pi / 2, 0, 0) for _ in range(22)]
    while growing:
        x, y, way, bend, age = growing.pop()
        bend = bend * 0.75 + chance.gauss(0, 0.14)          # wanders smoothly, like a root
        way += bend
        nx, ny = x + 9 * math.cos(way), y + 9 * math.sin(way)
        slow = 3 - 2 * openness(nx, ny)                     # it holds back behind words
        older = age + chance.uniform(0.025, 0.075) * slow
        lines.append((age, older, x, y, nx, ny))
        if older < 1:
            growing.append((nx, ny, way, bend, older))
            if chance.random() < 0.16:
                growing.append((nx, ny, way + chance.choice((-0.8, 0.8)), -bend, older + 0.05))
    return lines


class Space(Brush):
    web = None, []              # the tendrils, worked out once for each screen size

    def background(self):
        """A dark sky with no outline, fading to nothing at the bottom."""
        c = self.c
        c.push_group()
        c.set_source_rgba(*BACK, SOLID)
        c.paint()
        # Darker behind the words, so they stay easy to read.
        shade = cairo.LinearGradient(DIAL_X, 0, SYSTEM_X, 0)
        for n in range(33):
            dark = math.sin(math.pi * n / 32) ** 0.7 * 0.2
            shade.add_color_stop_rgba(n / 32, *mix(BACK, (0, 0, 0), 0.4), dark)
        c.set_source(shade)
        c.paint()
        self.nebula()
        for x, y in ((DIAL_X, DIAL_Y), (SYSTEM_X, SYSTEM_Y)):
            self.halo(x, y, 380, BLUE, 0.07)
        self.stars()
        c.set_operator(cairo.OPERATOR_DEST_IN)
        fade = cairo.LinearGradient(0, HEIGHT - FADE, 0, HEIGHT)
        # Several steps in a curve, because a straight fade leaves a visible line.
        for n in range(9):
            fade.add_color_stop_rgba(n / 8, 0, 0, 0, (1 + math.cos(math.pi * n / 8)) / 2)
        c.set_source(fade)
        c.paint()
        c.pop_group_to_source()
        c.paint()

    def nebula(self):
        """Glowing gas, worked out dot by dot on a small picture that's then blown up."""
        wide, high, edge = 512, math.ceil(512 * HEIGHT / WIDTH), 48
        row = wide + 2 * edge
        chance = random.Random(NEBULA)
        huge, big, medium, small, fine, east, south, hue = (
            noise(row, high + 2 * edge, across, chance)
            for across in (6, 12, 24, 50, 100, 15, 15, 5))
        picture = bytearray()
        for n in range(wide * high):
            x, y = n % wide * WIDTH / wide, n // wide * WIDTH / wide
            apart = math.hypot(min(abs(x - DIAL_X), abs(x - SYSTEM_X)), y - DIAL_Y)
            here = (n // wide + edge) * row + n % wide + edge
            # Looking a little to one side, by a different amount each time, curls the clouds.
            m = here + (east[here] - 128) // 3 + (south[here] - 128) // 3 * row
            rough = medium[m] * 5 + small[m] * 3 + fine[m] * 2 - 1275
            density = max((huge[here] * 8 + big[m] * 6 + rough) / 3570 - 0.40, 0) * 2
            wisp = max(1 - abs(rough + big[m] - 128) / 420, 0) ** 3
            light = min(density ** 1.5 * (0.35 + wisp), 1)
            # Brightest at the two round instruments.
            light *= CLOUDS * (0.28 + 0.95 * math.exp(-(apart / 330) ** 2))
            tint = mix(BLUE, VIOLET, min(max(hue[m] / 80 - 0.9, 0), 1))
            red, green, blue = mix(tint, WHITE, wisp * density * 0.3)
            picture += bytes(int(255 * light * part) for part in (blue, green, red, 0.8))
        gas = cairo.ImageSurface.create_for_data(picture, cairo.FORMAT_ARGB32, wide, high)
        blow_up(self.c, gas, WIDTH / wide)

    def stars(self):
        """Faint dust everywhere, and brighter stars only where there are no words."""
        sky = random.Random(42)     # the same stars every time
        for n in range(STARS):
            x, y = sky.uniform(0, WIDTH), sky.uniform(0, HEIGHT)
            rgb = mix(WHITE, sky.choice((BLUE, LILAC, CYAN)), sky.uniform(0, 0.6))
            size = 0.35 + 0.9 * sky.random() ** 6
            open_sky = all(openness(x + side, y) == 1 for side in (-13, 0, 13))
            self.disc(x, y, size if open_sky else min(size, 0.6), rgb,
                      sky.uniform(0.3, 1) if open_sky else sky.uniform(0.1, 0.4))
            if open_sky and n % 30 == 0:
                self.bright_star(x, y, sky.uniform(5, 11), rgb)

    def bright_star(self, x, y, reach, rgb):
        """One with a soft glow and a fine four-pointed glint, as a telescope shows it."""
        self.halo(x, y, reach, rgb, 0.4)
        self.c.new_path()
        for dx, dy in ((0, -1), (0.06, -0.06), (1, 0), (0.06, 0.06), (0, 1), (-0.06, 0.06),
                       (-1, 0), (-0.06, -0.06)):
            self.c.line_to(x + dx * reach, y + dy * reach)
        self.c.close_path()
        self.color(WHITE, 0.8)
        self.c.fill()
        self.disc(x, y, reach * 0.13, WHITE)

    def protomolecule(self):
        """Creeps in from the edges as the processor works harder."""
        reach = self.s["glow"]
        if reach <= 0.02:
            return
        if Space.web[0] != WIDTH:
            Space.web = WIDTH, [(*line, openness(*line[4:])) for line in tendrils()]
        bands, tips = {}, []
        for start, end, x, y, nx, ny, space in Space.web[1]:
            if start < reach and space:
                bands.setdefault((int(start * 4), space), []).append((x, y, nx, ny))
                if end >= reach:
                    tips.append((nx, ny, space))
        for (n, space), band in bands.items():
            thin, last = 1 - n * 0.2, None
            self.c.new_path()
            for x, y, nx, ny in band:
                if (x, y) != last:
                    self.c.move_to(x, y)
                self.c.line_to(nx, ny)
                last = nx, ny
            for width, rgb, strength in ((6, PROTO, 0.14), (1.5, PROTO, 0.75), (0.6, WHITE, 0.5)):
                self.c.set_line_width(width * thin)
                self.color(rgb, strength * thin * space)
                self.c.stroke_preserve()
        for x, y, space in tips:
            self.halo(x, y, 8, PROTO, 0.6 * space)
            self.disc(x, y, 1, WHITE, 0.9 * space)


# ---------- Drawing: the clock ----------

# How far out each part of the dial is
COILS, HOURS, MINUTES, SCALE, SHIP, FACE = 113, 136, 160, 194, 209, 250
# One side of the Rocinante, from nose to tail
HULL = ((16, 0), (15.5, 1.3), (8, 3.2), (6.5, 4.4), (-4, 5), (-5.5, 6), (-9.5, 6), (-11.5, 3),
        (-11.5, 0))
OCEAN = (0.30, 0.68, 1.0)       # the blue planet


def place(radius, turns):
    """A spot on the dial. Turns go clockwise from the top, so 0.25 is 3 o'clock."""
    angle = (turns - 0.25) * 2 * math.pi
    return radius * math.cos(angle), radius * math.sin(angle)


class Dial(Brush):
    def in_dial(self, part):
        self.c.save()
        self.c.translate(DIAL_X, DIAL_Y)
        part()
        self.c.restore()

    def ring(self, radius, width, rgb, alpha):
        """A thin circle that catches the light from the upper left, like polished metal."""
        shine = cairo.LinearGradient(*place(radius, 0.875), *place(radius, 0.375))
        for at, strength in ((0, 1), (0.45, 0.3), (0.75, 0.3), (1, 0.65)):
            shine.add_color_stop_rgba(at, *rgb, alpha * strength)
        self.arc(0, 0, radius, 0, 360)
        self.c.set_source(shine)
        self.c.set_line_width(width)
        self.c.stroke()

    def marks(self, inner, outer, turns, width, rgb, alpha):
        """Thin lines pointing at the middle, one for each number of turns."""
        self.c.new_path()
        for turn in turns:
            self.c.move_to(*place(inner, turn))
            self.c.line_to(*place(outer, turn))
        self.c.set_line_width(width)
        self.color(rgb, alpha)
        self.c.stroke()

    def reactor(self):
        """The face of the clock: everything that changes once a minute or less."""
        now = self.s["now"]
        # A dark well for the words, inside the glow of an arc reactor.
        well = cairo.RadialGradient(0, 0, 0, 0, 0, FACE)
        for at, rgb, alpha in ((0, BACK, 0.60), (0.34, BACK, 0.50), (0.42, BLUE, 0.16),
                               (0.44, CYAN, 0.30), (0.452, mix(CYAN, WHITE, 0.4), 0.60),
                               (0.464, CYAN, 0.30), (0.49, BLUE, 0.20), (0.59, BACK, 0.38),
                               (0.80, BACK, 0.38), (1, BACK, 0)):
            well.add_color_stop_rgba(at, *rgb, alpha)
        self.arc(0, 0, FACE, 0, 360)
        self.c.set_source(well)
        self.c.fill()
        # Twelve coils of fine wire, one at each hour.
        for n in range(12):
            middle = n * 30 - 90
            for radius in (COILS - 6, COILS + 6):
                self.arc(0, 0, radius, middle - 10, middle + 10)
                self.glow(0.9, CYAN, 0.7)
            self.marks(COILS - 6, COILS + 6, [(n + wire / 30) / 12 for wire in range(-10, 11, 4)],
                       0.9, mix(CYAN, WHITE, 0.5), 0.6)
        self.ring(COILS - 10, 1, CYAN, 0.6)
        self.ring(COILS + 11, 0.8, BLUE, 0.5)
        # The tracks the two planets follow.
        self.ring(HOURS, 1, LILAC, 0.5)
        self.marks(HOURS, HOURS + 3, [n / 48 for n in range(48)], 0.8, LILAC, 0.5)
        self.marks(HOURS - 4, HOURS + 4, [n / 12 for n in range(12)], 1.2, LILAC, 0.8)
        for n in (3, 6, 9, 12):
            x, y = place((HOURS + MINUTES) / 2, n / 12)
            self.text(str(n), x, y + 4.8, 14, WHITE, 0.9, font=LABEL_FONT)
        self.ring(MINUTES, 0.8, BLUE, 0.45)
        # The engraved scale: a line for each second, and four finer ones between.
        self.ring(SCALE + 6, 0.8, LILAC, 0.5)
        self.marks(SCALE + 2, SCALE + 6, [n / 300 for n in range(300)], 0.7, LILAC, 0.45)
        self.marks(SCALE - 4, SCALE + 6, [n / 60 for n in range(60)], 1, LILAC, 0.55)
        for n in range(12):
            x, y = place(SCALE - 17, n / 12)
            self.label(f"{n * 5 or 60:02}", x, y + 4.5, LILAC, 0.8, align=0.5)
        for n in range(4):
            self.bracket(n / 4 + 0.125)

        hour = now.tm_hour % 12 or 12
        self.label(time.strftime("%A", now), 0, -52, LILAC, align=0.5, size=15)
        self.text(f"{hour}:{now.tm_min:02}", 0, 16, 80, WHITE, font=THIN)
        self.text(time.strftime("%B ", now) + str(now.tm_mday), 0, 42, 17, WHITE, 0.85)
        weather = self.s["weather"]
        line = "  ".join(filter(None, (weather.get("degrees"), weather.get("text"))))
        self.text(line, 0, 66, 17, CYAN if weather.get("degrees") else LILAC, room=170,
                  font=NARROW)

    def bracket(self, turn):
        """One curved bracket around the dial, with its ends cut at an angle."""
        self.c.new_path()
        self.c.move_to(*place(DIAL_REACH - 9, turn - 0.062))
        self.c.line_to(*place(DIAL_REACH - 1, turn - 0.055))
        self.c.arc(0, 0, DIAL_REACH - 1, (turn - 0.305) * 2 * math.pi, (turn - 0.195) * 2 * math.pi)
        self.c.line_to(*place(DIAL_REACH - 9, turn + 0.062))
        self.c.set_line_width(1.3)
        self.color(CYAN, 0.7)
        self.c.stroke()

    def ticks(self):
        """What moves too slowly to see: the planets, and the seconds that have passed."""
        now = self.s["now"]
        for n in range(now.tm_sec + 1):
            fresh = 0.5 + 0.5 * math.exp((n - now.tm_sec) / 6)      # brightest near the ship
            self.marks(SCALE - (4 if n % 5 else 8), SCALE + 6, [n / 60], 1.6, CYAN, fresh)
        minute = (now.tm_min + now.tm_sec / 60) / 60
        hour = (now.tm_hour % 12 + minute) / 12
        self.trail(HOURS, hour, GOLD)
        self.trail(MINUTES, minute, OCEAN)

        # Hour hand: a ringed planet.
        x, y = place(HOURS, hour)
        self.planet(x, y, 8, GOLD, (0.45, 0.22, 0.12))
        self.c.save()
        self.c.translate(x, y)
        self.c.rotate(-0.4)
        self.c.scale(1, 0.32)
        self.arc(0, 0, 14, -30, 210)        # open at the back, behind the planet
        self.c.restore()
        self.c.set_line_width(1.8)
        self.color(GOLD, 0.9)
        self.c.stroke()

        # Minute hand: a blue planet. Its moon moves faster, so orbits() draws that.
        self.planet(*place(MINUTES, minute), 8.5, OCEAN, (0.05, 0.12, 0.40))

    def trail(self, radius, turn, rgb):
        """A fading line behind a planet, showing which way it's going."""
        fade = cairo.LinearGradient(*place(radius, turn), *place(radius, turn - 0.16))
        fade.add_color_stop_rgba(0, *rgb, 0.9)
        fade.add_color_stop_rgba(1, *rgb, 0)
        self.arc(0, 0, radius, turn * 360 - 148, turn * 360 - 90)
        self.c.set_source(fade)
        self.c.set_line_width(1.8)
        self.c.stroke()

    def orbits(self):
        """The two parts that sweep: the moon, and the ship, which is the second hand."""
        _, minute, second = self.s["clock"]
        x, y = place(MINUTES, minute / 60)
        mx, my = place(14, second / 15)
        self.disc(x + mx, y + my, 2.1, WHITE, 0.95)

        # The Rocinante burns, flips around 30 seconds, brakes, then flips back.
        since = (second - 1) % 60               # 28 to 30 and 58 to 60 are the flips
        braking = since >= 29
        flip = min(max((since - 28) / 2, 0), 1) + min(max((since - 58) / 2, 0), 1)
        flip = int(flip) + (3 - 2 * (flip % 1)) * (flip % 1) ** 2       # ease in and out
        burning = not (28 <= since < 30 or since >= 58)
        turn = second / 60
        if burning:
            self.plume(turn, 1 if braking else -1)
        self.rocinante(*place(SHIP, turn), (turn + flip / 2) * 2 * math.pi, burning)

    def plume(self, turn, way):
        """The drive's flame, one tapered shape that follows the dial."""
        self.c.new_path()
        for side in (1, -1):
            for n in range(13)[::side]:
                self.c.line_to(*place(SHIP + side * (3.2 - n * 0.25),
                                      turn + way * (0.012 + n * 0.011)))
        self.c.close_path()
        fade = cairo.LinearGradient(*place(SHIP, turn + way * 0.012),
                                    *place(SHIP, turn + way * 0.144))
        for far, rgb, alpha in ((0, WHITE, 0.95), (0.15, mix(ENGINE, WHITE, 0.4), 0.75),
                                (0.5, ENGINE, 0.3), (1, ENGINE, 0)):
            fade.add_color_stop_rgba(far, *rgb, alpha)
        self.c.set_source(fade)
        self.c.fill()

    def rocinante(self, x, y, heading, burning):
        """A small gunship, nose toward the heading, in radians."""
        c = self.c

        def shape(points, side=1):
            c.new_path()
            for px, py in points:
                c.line_to(px, py * side)
            c.close_path()

        c.save()
        c.translate(x, y)
        c.rotate(heading)
        if burning:
            self.halo(-16, 0, 17, ENGINE, 0.9)
            self.disc(-15.5, 0, 2.7, WHITE)
        shape(((-10, 1.8), (-15.5, 3), (-15.5, -3), (-10, -1.8)))       # the engine cone
        self.color((0.42, 0.46, 0.55))
        c.fill()
        # Two armored sides that meet along the spine. The one facing the light is brighter.
        for side in (1, -1):
            light = (0.5 + 0.5 * math.cos(heading + side * math.pi / 2 + 2.36)) ** 0.6
            shape(HULL, side)
            self.color(mix((0.38, 0.42, 0.52), (0.98, 0.99, 1.0), light))
            c.fill()
        c.new_path()
        for side in (1, -1):                    # an orange panel on each shoulder
            c.rectangle(-3.5, side * 3.4 - 0.8, 8, 1.6)
        self.color((0.95, 0.42, 0.16))
        c.fill()
        c.rectangle(6.8, -3.4, 0.9, 6.8)        # the seam behind the nose
        self.color((0.10, 0.12, 0.18), 0.8)
        c.fill()
        c.restore()

    def theme_dots(self):
        """One switch for each set of colors, under the dial."""
        hover = self.s["hover"]
        shown = hover[1] if hover and hover[0] == "theme" else THEME
        for n, (name, colors) in enumerate(THEMES.items()):
            x, y = DIAL_X + (n - 1.5) * 54, TABLE_Y + 1
            self.c.new_path()
            for px, py in ((-11, 6), (1, -6), (15, -6), (3, 6)):
                self.c.line_to(x - 2 + px, y + py)
            self.c.close_path()
            paint = cairo.LinearGradient(x - 14, 0, x + 14, 0)
            strength = 1 if name in (shown, THEME) else 0.75
            paint.add_color_stop_rgba(0, *colors["CYAN"], strength)
            paint.add_color_stop_rgba(1, *colors["VIOLET"], strength)
            self.c.set_source(paint)
            self.c.fill()
            if name == THEME:
                self.brackets(x - 21, y - 12, 42, 24, 5, WHITE, 0.95)
            self.spots.append((x - 26, y - 18, 52, 36, ("theme", name)))
        self.text(f"Colors: {shown}", DIAL_X, TABLE_Y + 37, 14, LILAC)


# ---------- Drawing: the ship's computer, weather and reminders ----------

# Where the warnings start: a busy processor or full memory, a low battery, a nearly full disk
HIGH, LOW, LOW_DISK = 0.85, 0.2, 0.1
# Small line drawings: each is a few lines through these points, about 12 out from the middle.
SHAPES = {
    "add": (((-9, 0), (9, 0)), ((0, -9), (0, 9))),
    "menu": (((-3, 12), (-3, 1), (-8, -4), (-8, -9), (-4, -12), (-4, -6), (0, -3), (4, -6),
              (4, -12), (8, -9), (8, -4), (3, 1), (3, 12), (-3, 12)),),
    "duplicates": (((-4, -4), (7, -4), (11, 0), (11, 12), (-4, 12), (-4, -4)),
                   ((-8, 6), (-11, 6), (-11, -12), (1, -12), (4, -9), (4, -8))),
    "arrow": (((-7, 2), (-9, 2), (-12, 5), (-12, 11), (12, 11), (12, 5), (9, 2), (7, 2)),
              ((0, 5), (0, -12)), ((-5, -7), (0, -12), (5, -7)), ((5, 7), (8, 7))),
    "circle": (((-10, 0), (-10, -5), (-5, -10), (5, -10), (10, -5)),
               ((10, -12), (10, -5), (3, -5)), ((-10, 12), (-10, 5), (-3, 5)),
               ((10, 0), (10, 5), (5, 10), (-5, 10), (-10, 5))),
    "pdf": (((-8, -12), (3, -12), (8, -7), (8, 12), (-8, 12), (-8, -12)),
            ((3, -12), (3, -7), (8, -7)), ((-4, 1), (4, 1)), ((-4, 6), (4, 6))),
    "sky": (((-2, -8), (0, 0), (8, 2), (0, 4), (-2, 12), (-4, 4), (-12, 2), (-4, 0), (-2, -8)),
            ((8, -12), (9, -9), (12, -8), (9, -7), (8, -4), (7, -7), (4, -8), (7, -9), (8, -12))),
    "other": (((-4, -8), (4, 0), (-4, 8)),),
    "bolt": (((3, -11), (-6, 2), (0, 2), (-3, 11), (6, -2), (0, -2), (3, -11)),),
    "star": (((0, -10), (2, -2), (10, 0), (2, 2), (0, 10), (-2, 2), (-10, 0), (-2, -2),
              (0, -10)),),
    "safe": (((0, -12), (10, -8), (10, 2), (0, 12), (-10, 2), (-10, -8), (0, -12)),
             ((-5, -1), (-1, 4), (5, -5))),
    "late": (((0, -11), (12, 10), (-12, 10), (0, -11)), ((0, -4), (0, 3)), ((0, 6), (0, 7.5)))}
# What falls from the cloud for each of the weather service's code numbers:
# , drizzle   / rain   * snow   z lightning
FALLING = {51: ",,", 53: ",,,", 55: ",,,,", 56: ",*", 57: ",*,", 61: "//", 63: "///", 65: "////",
           66: "/*", 67: "/*/", 71: "**", 73: "***", 75: "****", 77: "***", 80: "//", 81: "///",
           82: "////", 85: "**", 86: "***", 95: "/z/", 96: "/z/", 99: "/z/"}
SUNNY = 0, 1, 2, 80, 81, 82, 85, 86     # the sun shows too
SNOWY = 71, 73, 75, 77, 85, 86


class Ship(Brush):
    def gauges(self):
        """The reactor as a big dial, with the quieter levels as bars beside it."""
        s = self.s
        self.reactor_gauge(LEFT + 70, GAUGE_Y, s["cpu"], s["cpu"] > HIGH)
        free, battery = 1 - s["disk"], s["battery"]
        bars = [("MEMORY", s["memory"], f"{s['memory'] * 100:.0f}", "%", "MEMORY HIGH",
                 s["memory"] > HIGH, (HIGH, 1)),
                ("CARGO FREE", free, f"{s['free'] / 1024**3:.0f}", " GB", "DISK ALMOST FULL",
                 free < LOW_DISK, (0, LOW_DISK))]
        if battery is not None:
            bars.append(("CHARGING" if s["charging"] else "BATTERY", battery,
                         f"{battery * 100:.0f}", "%", "BATTERY LOW",
                         battery < LOW and not s["charging"], (0, LOW)))
        x, right = LEFT + 164, LEFT + ROOM
        for n, (name, level, number, unit, warning, warn, zone) in enumerate(bars):
            y = GAUGE_Y - 11 + 54 * (n - (len(bars) - 1) / 2)
            used = self.gauge_name(warning if warn else name, x, y, warn)
            if name == "CHARGING":
                self.shape("bolt", x + used + 13, y - 5, CYAN, 0.6)
            self.amount(number, unit, right, y, 20, AMBER if warn else WHITE)
            self.level_bar(x, y + 13, right - x, level, AMBER if warn else CYAN, zone=zone)

    def reactor_gauge(self, x, y, level, warn):
        rgb = AMBER if warn else CYAN
        self.halo(x, y, 74 if warn else 52, rgb, 0.26)      # small is cheaper
        # The scale, the part of it that's too high, the part in use, and a mark every tenth.
        for r, start, end, width, dash, color, alpha in (
                (60, 0, 1, 8, (2.7, 2.1), LILAC, 0.22), (60, HIGH, 1, 8, (2.7, 2.1), AMBER, 0.22),
                (60, 0, level, 12, (), rgb, 0.16), (60, 0, level, 8, (2.7, 2.1), rgb, 1),
                (51, 0, 1, 0.8, (), LILAC, 0.35), (68, 0, 1.004, 4, (1, 31.04), LILAC, 0.8)):
            if end > start:
                self.arc(x, y, r, 135 + 270 * start, 135 + 270 * end)
                self.c.set_line_width(width)
                self.c.set_dash(dash, r * math.radians(270 * start))
                self.color(color, alpha)
                self.c.stroke()
        self.c.set_dash(())
        # The needle.
        way = math.radians(135 + 270 * level)
        self.c.move_to(x + 49 * math.cos(way), y + 49 * math.sin(way))
        self.c.line_to(x + 71 * math.cos(way), y + 71 * math.sin(way))
        self.glow(1.8, WHITE)
        used = self.text(f"{level * 100:.0f}", x - 8, y + 16, 46, WHITE, font=THIN)
        self.text("%", x - 6 + used / 2, y + 16, 17, LILAC, align=0)
        self.gauge_name("PROCESSOR HIGH" if warn else "REACTOR", x, y + 65, warn, 0.5)

    def gauge_name(self, words, x, y, warn, align=0):
        """A gauge's name, or a solid tag with the warning in plain words."""
        if not warn:
            return self.label(words, x, y, align=align)
        width = self.words_width(words, 13) + 1.17 * (len(words) - 1) + 14     # letters, gaps, ends
        self.cut_box(x - width * align, y - 13, width, 17, 5)
        self.color(AMBER)
        self.c.fill()
        self.label(words, x + width * (0.5 - align), y, BACK, align=0.5)
        return width

    def amount(self, number, unit, right, y, size, rgb=WHITE):
        """A number with its unit smaller beside it, ending at the right."""
        used = self.text(unit, right, y, max(size * 0.7, 13), LILAC, align=1)
        self.text(number, right - used - 1.5, y, size, rgb, align=1)

    def level_bar(self, x, y, width, level, rgb, height=7, zone=(0, 0)):
        """A row of slanted marks, lit up to the level. The zone is where it's a warning."""
        c, level = self.c, min(max(level, 0), 1)
        c.save()
        c.transform(cairo.Matrix(1, 0, -0.5, 1, x + height / 4, y))
        width -= height / 2
        for start, end, thick, dash, color, alpha in (
                (0, 1, height, (2.8, 2.2), LILAC, 0.22), (*zone, height, (2.8, 2.2), AMBER, 0.22),
                (0, level, height + 4, (), rgb, 0.13), (0, level, height, (2.8, 2.2), rgb, 0.95)):
            if end > start:
                c.move_to(width * start, 0)
                c.line_to(width * end, 0)
                c.set_line_width(thick)
                c.set_dash(dash, width * start)
                self.color(color, alpha)
                c.stroke()
        c.set_dash(())
        if height > 5:                                  # the thin ones don't need a pointer
            c.move_to(width * level, -height / 2 - 1.5)
            c.line_to(width * level, height / 2 + 1.5)
            c.set_line_width(1.8)
            self.color(WHITE)
            c.stroke()
        c.restore()

    def shape(self, name, x, y, rgb, size=1.0):
        """One of the small line drawings, with lines the same width at any size."""
        self.c.new_path()
        for points in SHAPES.get(name, SHAPES["other"]):
            self.c.new_sub_path()
            for px, py in points:
                self.c.line_to(x + px * size, y + py * size)
        self.c.set_line_width(1.4)
        self.color(rgb)
        self.c.stroke()

    def network(self):
        s, drives = self.s, self.s["drives"]
        y = NET_Y if drives else NET_Y + 8              # centered when there's no drive to list
        self.label("Comms", LEFT, y)
        for x, up, speed_now in ((LEFT + 164, False, s["down"]), (LEFT + 264, True, s["up"])):
            number, unit = speed(speed_now).split()
            self.arrow(x, y, up, CYAN, 11)
            used = self.text(number, x + 17, y, 17, WHITE, align=0)
            self.text(unit, x + 20 + used, y, 13, LILAC, align=0)
        if drives:
            self.text("Plugged in: " + ", ".join(drives), LEFT, NET_Y + 32, 14, LILAC, align=0,
                      room=ROOM)

    def wash(self, x, y, w, h, cut, rgb, alpha):
        """Fill a cut box with light that fades out to the right."""
        light = cairo.LinearGradient(x, y, x + w, y + h * 0.5)
        light.add_color_stop_rgba(0, *rgb, alpha)
        light.add_color_stop_rgba(1, *rgb, alpha * 0.1)
        self.cut_box(x, y, w, h, cut)
        self.c.set_source(light)
        self.c.fill()

    def music(self):
        song, y = self.s["music"], MUSIC_Y + 32
        self.wash(LEFT, MUSIC_Y, ROOM, 64, 9, CYAN if song else LILAC, 0.10 if song else 0.05)
        self.brackets(LEFT, MUSIC_Y, ROOM, 64, 9, CYAN if song else LILAC, 0.8 if song else 0.4)
        if not song:
            self.text("No music playing", LEFT + 16, y + 5, 15, LILAC, align=0)
            return
        self.text(song["title"] or "Unknown song", LEFT + 16, y - 3, 15, WHITE, align=0,
                  room=ROOM - 130, font=LABEL_FONT)
        self.text(song["artist"], LEFT + 16, y + 17, 14, LILAC, align=0, room=ROOM - 130)
        right = LEFT + ROOM
        for x, action in ((right - 99, "Previous"), (right - 60, "PlayPause"),
                          (right - 21, "Next")):
            self.spots.append((x - 19.5, y - 26, 39, 52, ("music", action)))
            hover = self.s["hover"] == ("music", action)
            if action == "PlayPause":
                self.cut_box(x - 18, y - 18, 36, 36, 8)
                self.color(CYAN, 0.35 if hover else 0.12)
                self.c.fill_preserve()
                self.c.set_line_width(1.2)
                self.color(CYAN)
                self.c.stroke()
            self.color(WHITE if hover or action == "PlayPause" else CYAN)
            if action == "PlayPause" and song["playing"]:
                self.c.rectangle(x - 5.5, y - 8, 3.5, 16)
                self.c.rectangle(x + 2, y - 8, 3.5, 16)
            elif action == "PlayPause":
                self.triangle(x + 1, y, 8)
            else:
                way = 1 if action == "Next" else -1
                self.triangle(x - 2 * way, y, 7 * way)
                self.c.rectangle(x + (5.5 if way == 1 else -7.5), y - 7, 2, 14)
            self.c.fill()

    def triangle(self, x, y, size):
        self.c.move_to(x - size * 0.8, y - abs(size))
        self.c.line_to(x + size * 0.9, y)
        self.c.line_to(x - size * 0.8, y + abs(size))
        self.c.close_path()

    def buttons(self):
        """A row of cockpit switches. The blank ones are dimmer, with a plus sign."""
        gap, height, row = 8, 96, self.s["buttons"]
        if not row:         # every button can be hidden
            return
        width = (ROOM - gap * (len(row) - 1)) / len(row)
        for n, (name, button) in enumerate(row.items()):
            label, picture, _ = button or ("Add", "add", ())
            x, y = LEFT + n * (width + gap), BUTTON_Y
            middle = x + width / 2
            hover = self.s["hover"] == ("tool", name)
            self.cut_box(x, y, width, height, 9)
            light = cairo.LinearGradient(0, y, 0, y + height)
            light.add_color_stop_rgba(0, *CYAN, 0.30 if hover else 0.10)
            light.add_color_stop_rgba(1, *CYAN, 0.08 if hover else 0.02)
            self.c.set_source(light)
            self.c.fill_preserve()
            if hover:
                self.glow(1.2, CYAN)
            self.brackets(x, y, width, height, 9, WHITE if hover else CYAN,
                          1 if button or hover else 0.45)
            self.halo(middle, y + 30, 30, CYAN, 0.45 if hover else 0.16 if button else 0.06)
            self.shape(picture, middle, y + 30, WHITE if hover else CYAN if button else LILAC, 1.1)
            # Long names go on two lines, split as evenly as they can be.
            words = label.split()
            lines = min(((" ".join(words[:k]), " ".join(words[k:])) for k in range(len(words))),
                        key=lambda pair: max(map(len, pair)))
            first = 66 if lines[0] else 57              # one line sits in the middle of the two
            for k, line in enumerate(lines):
                self.text(line, middle, y + first + 17 * k, 14,
                          WHITE if button or hover else LILAC, room=width - 6, font=LABEL_FONT)
            self.spots.append((x, y, width, height, ("tool", name)))

    def forecast(self):
        """Today, large, then the next three days beside it."""
        now, weather = self.s["now"], self.s["weather"]
        days = [d for d in weather.get("days") or ()
                if d["code"] is not None and d["high"] is not None and d["low"] is not None
                and time.localtime(d["time"] + 43200)[:3] >= now[:3]]
        if not days:
            self.heading("Forecast", DAYS_X, DAYS_Y, DAY_WIDTH * 4)
            self.weather_icon(DAYS_X + 34, DAYS_Y + 46, 3, 2)
            self.text(weather["text"], DAYS_X + 82, DAYS_Y + 44, 17, WHITE, align=0)
            self.text("Choose a city to see the forecast" if weather["text"] == "No city set" else
                      "The forecast will show here", DAYS_X + 82, DAYS_Y + 65, 14, LILAC, align=0)
            return
        for n, day in enumerate(days[:4]):
            when = time.localtime(day["time"] + 43200)
            name = "Today" if when[:3] == now[:3] else time.strftime("%a", when)
            high, low = f"{day['high']:.0f}°", f"{day['low']:.0f}°"
            rain = "" if day["rain"] is None else \
                f"{day['rain']:.0f}% {'snow' if day['code'] in SNOWY else 'rain'}"
            rgb = PROTO if rain and day["rain"] >= 30 else LILAC
            if n == 0:
                self.heading(name, DAYS_X, DAYS_Y, 140)
                self.weather_icon(DAYS_X + 28, DAYS_Y + 45, day["code"], 1.9)
                self.text(high, DAYS_X + 74, DAYS_Y + 51, 46 if len(high) < 4 else 40, WHITE,
                          align=0, font=THIN)
                self.text("Low " + low, DAYS_X + 76, DAYS_Y + 75, 17, LILAC, align=0)
                self.text(WEATHER.get(day["code"], ""), DAYS_X, DAYS_Y + 98, 15, WHITE, align=0)
                self.text(rain, DAYS_X, DAYS_Y + 117, 15, rgb, align=0)
                continue
            x = DAYS_X + 179 + 63 * (n - 1)
            self.label(name, x, DAYS_Y, align=0.5)
            self.weather_icon(x, DAYS_Y + 34, day["code"])
            self.text(high, x + 3, DAYS_Y + 76, 20, WHITE)
            self.text(low, x + 3, DAYS_Y + 95, 15, LILAC)
            self.text(rain, x, DAYS_Y + 117, 13, rgb, font=LABEL_FONT)

    def credit(self):
        """Who the weather comes from. Their license asks for this beside the weather."""
        if self.s["weather"].get("days"):
            hover = self.s["hover"] == ("credit", "weather")
            width = self.text("Weather by Open-Meteo.com", DAYS_X, DAYS_Y + 136, 13,
                              WHITE if hover else LILAC, align=0, font=LABEL_FONT)
            self.spots.append((DAYS_X, DAYS_Y + 122, width, 19, ("credit", "weather")))

    def cloud(self, x, y, size):
        """The outline of a cloud, ready to draw."""
        self.c.new_path()
        for dx, dy, r, start, end in ((-8, 2.5, 5, 90, 264.4), (-1, -2, 7.5, 183.6, 350.3),
                                      (8, 2, 5.5, 253, 450)):
            self.c.arc(x + dx * size, y + dy * size, r * size, math.radians(start),
                       math.radians(end))
        self.c.close_path()

    def weather_icon(self, x, y, code, size=1):
        """A small line drawing for one of the weather service's code numbers."""
        c, line, marks = self.c, 1.4 / size, FALLING.get(code, "")
        c.save()
        c.translate(x, y)
        c.scale(size, size)
        cx, cy, fit = (6, 7, 0.55) if code == 1 else (0, -3 if marks or code in (45, 48) else 1, 1)
        if code in SUNNY:
            sx, sy, r = (0, 0, 6.5) if code < 2 else (8, cy - 7, 5)
            if code:                                    # the sun goes behind the cloud
                c.save()
                self.cloud(cx, cy, fit)
                c.rectangle(-30, -30, 60, 60)
                c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
                c.clip()
            self.halo(sx, sy, r * 2.6, GOLD, 0.4)
            c.new_path()
            c.arc(sx, sy, r, 0, 2 * math.pi)
            for n in range(8):
                a = n * math.pi / 4
                c.move_to(sx + (r + 3) * math.cos(a), sy + (r + 3) * math.sin(a))
                c.line_to(sx + (r + 6) * math.cos(a), sy + (r + 6) * math.sin(a))
            c.set_line_width(line)
            self.color(GOLD)
            c.stroke()
            if code:
                c.restore()
        if code:
            self.cloud(cx, cy, fit)
            light = cairo.LinearGradient(0, cy - 9, 0, cy + 8)
            light.add_color_stop_rgba(0, *WHITE, 0.30)
            light.add_color_stop_rgba(1, *WHITE, 0.04)
            c.set_source(light)
            c.fill_preserve()
            c.set_line_width(line)
            self.color(WHITE)
            c.stroke()
        if code in (45, 48):
            for left, right, down in ((-13, 6, 8.5), (-8, 13, 12.5)):
                c.move_to(left, down)
                c.line_to(right, down)
            self.color(LILAC)
            c.stroke()
        for n, mark in enumerate(marks):
            self.falling(mark, (n - (len(marks) - 1) / 2) * 7.5, 10.5, line)
        c.restore()

    def falling(self, mark, x, y, line):
        """One raindrop, snowflake or lightning bolt under a cloud."""
        self.c.set_line_width(line)
        if mark == "*":
            for a in (0, 60, 120):
                dx, dy = 2.7 * math.cos(math.radians(a)), 2.7 * math.sin(math.radians(a))
                self.c.move_to(x - dx, y - dy)
                self.c.line_to(x + dx, y + dy)
            self.color(WHITE)
        elif mark == "z":
            for px, py in ((2, -6), (-3, 1), (1, 1), (-1.5, 7)):
                self.c.line_to(x + px, y + py)
            self.color(WHITE)
        else:
            tall = 4 if mark == "/" else 1.7
            self.c.move_to(x + tall / 2, y - tall)
            self.c.line_to(x - tall / 2, y + tall)
            self.color(PROTO)
        self.c.stroke()

    def backup(self):
        """When the next backup is due, and tonight's clouds, under the moon."""
        clouds, state, y = self.s["weather"].get("clouds"), self.s["backup"], NOTES_Y
        if state:
            now, late = time.mktime(self.s["now"]), state["overdue"]
            hover = self.s["hover"] == ("backup", "open")
            line, extra = backup_reminder.words(state, now)
            box = DAYS_X, y, DAY_WIDTH * 4, 54
            rgb = AMBER if late else CYAN
            self.wash(*box, 9, rgb, 0.42 if late else 0.14 if hover else 0.05)
            self.brackets(*box, 9, rgb, 1 if late or hover else 0.4)
            if late:
                self.cut_box(DAYS_X - 0.7, y - 0.7, 45, box[3] + 1.4, 9)
                self.color(AMBER)
                self.c.fill()
            self.shape("late" if late else "safe", DAYS_X + 22, y + 27, BACK if late else CYAN)
            self.note(y, line, "Click to open Pika" if hover else extra, late)
            self.shape("other", DAYS_X + box[2] - 16, y + 27, rgb, 0.6)
            if not late:
                self.level_bar(DAYS_X + 54, y + 48, 240, (now - state["last"])
                               / (state["due"] - state["last"]), CYAN, 3)
            self.spots.append((*box, ("backup", "open")))
            y += 60
        if clouds is not None:
            line = ("Clear skies tonight" if clouds < 25 else
                    "Some clouds tonight" if clouds < 65 else "Cloudy tonight")
            extra = ("Great for stargazing" if clouds < 25 else
                     "You may see some stars" if clouds < 65 else "Not a night for stargazing")
            if clouds >= 25:
                self.weather_icon(DAYS_X + 20, y + 28, 3, 1.1)
            if clouds < 65:
                x, up, size = (22, 28, 1.1) if clouds < 25 else (36, 13, 0.6)
                self.shape("star", DAYS_X + x, y + up, WHITE, size)
            self.note(y, line, extra)

    def note(self, y, line, extra, warn=False):
        room = DAY_WIDTH * 4 - 84
        self.text(line, DAYS_X + 54, y + 21, 20 if warn else 17, WHITE, bold=warn, align=0,
                  room=room)
        self.text(extra, DAYS_X + 54, y + 39, 14, WHITE if warn else LILAC, align=0, room=room)


# ---------- Drawing: the moon, planets and night sky ----------

# size, lit side, night side
LOOKS = {"Mercury": (4.2, (0.78, 0.73, 0.70), (0.14, 0.12, 0.14)),
         "Venus": (6.6, (1.0, 0.93, 0.74), (0.30, 0.20, 0.08)),
         "Earth": (7.2, (0.22, 0.55, 0.98), (0.01, 0.04, 0.16)),
         "Mars": (5.4, (0.96, 0.45, 0.27), (0.20, 0.04, 0.03)),
         "Jupiter": (12.5, (0.95, 0.83, 0.68), (0.20, 0.11, 0.08)),
         "Saturn": (9, (0.98, 0.84, 0.58), (0.24, 0.14, 0.06)),
         "Uranus": (7.6, (0.62, 0.92, 0.94), (0.04, 0.16, 0.22)),
         "Neptune": (7.6, (0.28, 0.45, 1.0), (0.02, 0.04, 0.20)),
         "Ceres": (3.2, (0.80, 0.78, 0.76), (0.18, 0.16, 0.17)),
         "Eros": (2.6, (0.86, 0.72, 0.58), (0.22, 0.14, 0.10))}
# What each planet is known for, as soft ovals on a ball of size 1: across, down, width, height,
# color, strength
RUST, SAND, LAND, ICE = (0.62, 0.34, 0.20), (0.80, 0.60, 0.40), (0.42, 0.62, 0.34), (1, 1, 1)
MARKS = {"Jupiter": ((0, -0.72, 1, 0.16, SAND, 0.7), (0, -0.27, 1.1, 0.15, RUST, 0.85),
                     (0, 0.24, 1.1, 0.13, RUST, 0.7), (0, 0.66, 1, 0.14, SAND, 0.8),
                     (0.34, 0.38, 0.22, 0.13, (0.80, 0.26, 0.14), 0.95)),
         "Saturn": ((0, -0.45, 1.1, 0.12, SAND, 0.7), (0, 0.35, 1.1, 0.14, SAND, 0.6)),
         "Earth": ((-0.35, -0.30, 0.42, 0.34, LAND, 0.9), (-0.10, 0.45, 0.24, 0.36, LAND, 0.9),
                   (0.62, -0.10, 0.30, 0.42, LAND, 0.8), (0.10, -0.95, 0.5, 0.18, ICE, 0.95),
                   (0.15, 0.10, 0.6, 0.07, ICE, 0.6), (-0.3, 0.75, 0.6, 0.07, ICE, 0.6)),
         "Mars": ((0, -0.92, 0.4, 0.16, ICE, 0.9), (0.10, 0.18, 0.6, 0.2, RUST, 0.7)),
         "Neptune": ((-0.15, 0.15, 0.3, 0.14, (0.05, 0.12, 0.5), 0.8),
                     (0.1, -0.4, 0.6, 0.05, ICE, 0.5))}
# Rings around planets: lean, how open they look, then size, width and strength of each
HOOPS = {"Saturn": (-0.4, 0.34, ((1.52, 0.30, 0.9), (1.93, 0.22, 0.6))),
         "Uranus": (1.3, 0.24, ((1.75, 0.09, 0.55),))}
# How far out each planet is drawn
RINGS = {"Mercury": 31, "Venus": 48, "Earth": 66, "Mars": 84, "Jupiter": 130, "Saturn": 152,
         "Uranus": 169, "Neptune": 185}
BELT = 94, 113                  # the asteroid belt, between Mars and Jupiter
GATE = 178, 250                 # The Expanse's Ring, just past Uranus: the one made-up thing here
RIM = 224                       # the edge, with a tick for each day of the year
# The moon's dark seas where they really are: degrees east and north of the middle, and size
SEAS = ((-17, 33, 17), (18, 27, 11), (31, 10, 13), (24, 18, 7), (24, 2, 7), (59, 17, 8),
        (50, -4, 9), (53, -12, 6), (43, 2, 6), (35, -15, 6), (-15, -20, 10), (-24, -12, 8),
        (-39, -24, 7), (-32, -5, 9), (-30, 7, 10), (-46, 2, 11), (-50, 17, 13), (-60, 12, 12),
        (-55, 32, 12), (-40, 46, 8), (4, 13, 3.5), (-68, -5, 3),
        (-45, 54, 7), (-31, 57, 7), (-18, 57, 7), (-6, 58, 7), (6, 57, 7), (17, 57, 7), (29, 55, 7))
# Its bright young craters: degrees east and north, size, and how far their rays reach
CRATERS = ((-11, -43, 3.2, 52), (-20, 10, 2.8, 15), (-38, 8, 1.8, 11), (-47, 24, 2, 9),
           (47, 16, 1.5, 10), (61, -9, 2.4, 8), (39, -56, 1.6, 14), (63, 36, 1.6, 12))


def overlap(a, b):
    """How much two boxes cover each other. Boxes are left, top, right, bottom."""
    return (max(0, min(a[2], b[2]) - max(a[0], b[0]))
            * max(0, min(a[3], b[3]) - max(a[1], b[1])))


def gap(box, x, y):
    """How far a spot is from the edge of a box."""
    return math.hypot(max(box[0] - x, 0, x - box[2]), max(box[1] - y, 0, y - box[3]))


class Sky(Brush):
    # ----- shared by the pictures below -----

    def soft_oval(self, x, y, wide, high, rgb, alpha):
        self.c.save()
        self.c.translate(x, y)
        self.c.scale(wide, high)
        self.disc(0, 0, 1, rgb, alpha)
        self.c.restore()

    def connect(self, a, b, rgb, alpha, width=0.9):
        """A thin straight line between two points."""
        self.c.new_path()
        self.c.move_to(*a)
        self.c.line_to(*b)
        self.c.set_line_width(width)
        self.color(rgb, alpha)
        self.c.stroke()

    def fading_line(self, left, right, y, rgb, alpha, width=0.9):
        """A level line that fades away at both ends."""
        fade = cairo.LinearGradient(left, 0, right, 0)
        for spot, strength in ((0, 0), (0.15, alpha), (0.85, alpha), (1, 0)):
            fade.add_color_stop_rgba(spot, *rgb, strength)
        self.c.new_path()
        self.c.move_to(left, y)
        self.c.line_to(right, y)
        self.c.set_line_width(width)
        self.c.set_source(fade)
        self.c.stroke()

    def hoops(self, name, start):
        """Half of a planet's rings: the back from 180 degrees, or the front from 0."""
        lean, open_, bands = HOOPS.get(name, (0, 1, ()))
        self.c.save()
        self.c.rotate(lean)
        self.c.scale(1, open_)
        for size, width, alpha in bands:
            self.arc(0, 0, size, start, start + 180)
            self.c.set_line_width(width)
            self.color(mix(LOOKS[name][1], WHITE, 0.3), alpha)
            self.c.stroke()
        self.c.restore()

    def globe(self, name, x, y, scale=1.0, sun=-2.4):
        """Draw a planet, lit from the sun's direction in radians."""
        c, (size, bright, dark) = self.c, LOOKS[name]
        size *= scale
        self.halo(x, y, size * 2.4, bright, 0.38)
        c.save()
        c.translate(x, y)
        c.scale(size, size)
        self.hoops(name, 180)
        c.save()
        c.arc(0, 0, 1, 0, 2 * math.pi)
        c.clip()
        self.color(bright)
        c.paint()
        for mark in MARKS.get(name, ()):
            self.soft_oval(*mark)
        px, py = math.cos(sun), math.sin(sun)
        shade = cairo.RadialGradient(px * 0.55, py * 0.55, 0, px * 0.35, py * 0.35, 1.3)
        shade.add_color_stop_rgba(0, 1, 1, 1, 0.6)
        shade.add_color_stop_rgba(0.4, 1, 1, 1, 0)
        shade.add_color_stop_rgba(0.65, *dark, 0.25)
        shade.add_color_stop_rgba(1, *dark, 0.96)
        c.set_source(shade)
        c.paint()
        c.restore()
        self.hoops(name, 0)
        c.restore()

    def reach(self, name, scale=1.0):
        """How far a planet sticks out, counting Saturn's rings."""
        return LOOKS[name][0] * scale * (1.9 if name == "Saturn" else 1)

    def name_spots(self, marks, taken, outside):
        """The clearest place for each name, near its planet but not covering anything.

        Marks are {name: (x, y, size, width of the words)}. Taken holds boxes to keep off, and
        outside(box) says how far a box is out of bounds. Returns {name: (box, how far away)}.
        """
        taken = taken + [(x - r - 4, y - r - 4, x + r + 4, y + r + 4)
                         for x, y, r, _ in marks.values()]
        choices = {}
        for name, (x, y, r, wide) in marks.items():
            choices[name] = []
            wider = x - r - 44 - wide, y - r - 56, x + r + 44 + wide, y + r + 56
            nearby = [box for box in taken if overlap(box, wider)]
            for away in (5, 14, 26, 42):
                for turn in range(0, 360, 30):
                    a, b = math.cos(math.radians(turn)), math.sin(math.radians(turn))
                    left = x + a * (r + away + wide / 2) - wide / 2
                    top = y + b * (r + away + 6) - 6
                    box = left, top, left + wide, top + 12
                    cost = away * 4 + abs(b) * 5 + 60 * outside(box) + 8 * sum(
                        overlap(box, other) for other in nearby)
                    # It has to be clear whose name it is.
                    if any(gap(box, *mark[:2]) < gap(box, x, y) + 4
                           for other, mark in marks.items() if other != name):
                        cost += 200
                    choices[name].append((cost, box, away))
        spots = {}
        for _ in range(3):          # going round again lets the first ones make way
            for name, found in choices.items():
                others = [spot[0] for other, spot in spots.items() if other != name]
                spots[name] = min(found, key=lambda choice: choice[0] + 9 * sum(
                    overlap(choice[1], other) + overlap(choice[1], (
                        other[0] - 9, other[1] - 9, other[2] + 9, other[3] + 9)) / 6
                    for other in others))[1:]
        return spots

    def leader(self, x, y, size, box, rgb):
        """A thin line from a planet to a name that had to move away from it."""
        a, b = min(max(x, box[0]), box[2]), min(max(y, box[1]), box[3])
        far = math.hypot(a - x, b - y)
        start = x + (a - x) * (size + 2) / far, y + (b - y) * (size + 2) / far
        self.connect(start, (a, b), rgb, 0.5)

    # ----- the moon, sunrise and sunset -----

    def moon(self):
        view = self.s["sky"]
        self.moon_disc(DAYS_X + 78, MOON_Y, 62, view["angle"], view["south"])
        x, right = DAYS_X + 170, DAYS_X + DAY_WIDTH * 4
        self.text(view["phase"], x, MOON_Y - 58, 20, WHITE, align=0, room=right - x)
        self.text(f"{view['lit']:.0%} lit", x, MOON_Y - 36, 15, WHITE, 0.85, align=0)
        if view["full"]:
            self.text(view["full_name"], x, MOON_Y - 12, 14, LILAC, align=0)
            self.text(sky.date_text(view["full"], view["now"]), x, MOON_Y + 6, 14, LILAC, align=0)
        self.fading_line(x - 24, right, MOON_Y + 21, CYAN, 0.35)
        if view["sunrise"] or view["sunset"]:
            for y, name, when in ((MOON_Y + 45, "Sunrise", view["sunrise"]),
                                  (MOON_Y + 71, "Sunset", view["sunset"])):
                self.half_sun(x + 9, y - 1, name == "Sunrise")
                self.text(name, x + 26, y, 14, LILAC, align=0)
                self.text(sky.clock_text(when) if when else "none today", right, y, 17, WHITE,
                          align=1)
        else:
            words = "Set a city for sun times" if view["view"] is None else \
                "Sun stays up today" if view["sun_up"] else "Sun stays down today"
            self.text(words, x, MOON_Y + 48, 14, WHITE, 0.85, align=0)

    def half_sun(self, x, y, rising):
        """A sun on the horizon, with an arrow for which way it's going."""
        self.halo(x, y, 15, GOLD, 0.4 if rising else 0.25)
        self.c.new_path()
        self.c.arc(x, y, 5.5, math.pi, 0)
        self.color(GOLD)
        self.c.fill()
        self.fading_line(x - 13, x + 13, y + 1.2, GOLD, 0.9)
        self.arrow(x - 3, y - 8 if rising else y - 7.5, rising, GOLD, 6)

    def moon_disc(self, x, y, r, angle, flip):
        """The moon as it looks today. An angle of 180 is full."""
        c = self.c
        lit = (1 - math.cos(math.radians(angle))) / 2
        side = 1 if angle < 180 else -1         # growing moons are lit on the right up north
        toward = r * 0.5 * (1 - lit) * (-side if flip else side)
        self.halo(x + toward, y, r * 1.75, mix(WHITE, BLUE, 0.3), 0.06 + 0.32 * lit)
        c.save()
        c.translate(x, y)
        c.scale(r, r)
        if flip:                    # south of the equator, you see it the other way up
            c.rotate(math.pi)
        c.rectangle(-1.02, -1.02, 2.04, 2.04)
        c.clip()
        c.push_group()
        self.moon_face()
        # The shadow is painted in steps, each smaller and darker, so its edge is soft. Earth's
        # own light leaves the dark part faintly visible, and most of all near a new moon.
        turned = 180 - abs(180 - angle)
        soft, steps = min(32, 180 - turned, turned * 0.6), 28
        curve = [math.pi * n / 40 for n in range(-20, 21)]
        c.push_group()
        c.set_operator(cairo.OPERATOR_SOURCE)
        for step in range(1, steps + 1):
            left = 1 - step / steps
            edge = math.cos(math.radians(turned - soft * left))
            c.new_path()
            for a in curve:
                c.line_to(-side * 1.1 * math.cos(a), 1.1 * math.sin(a))
            for a in curve[::-1]:
                c.line_to(side * edge * 1.003 * math.cos(a), 1.003 * math.sin(a))
            c.close_path()
            self.color((0.035, 0.05, 0.12), (0.95 - 0.10 * (1 - lit)) * (1 - left ** 1.3))
            c.fill()
        c.pop_group_to_source()
        c.paint()
        c.pop_group_to_source()     # cut to a circle just once, so no bright edge is left behind
        c.arc(0, 0, 1, 0, 2 * math.pi)
        c.fill()
        c.restore()

    def moon_face(self):
        """The near side fully lit, as a ball of size 1: seas, craters and their rays."""
        c = self.c

        def at(east, north):
            east, north = math.radians(east), math.radians(north)
            return math.cos(north) * math.sin(east), -math.sin(north)

        self.color((0.93, 0.92, 0.88))
        c.paint()
        grain = random.Random(5)
        for _ in range(70):         # uneven ground
            self.halo(*at(grain.uniform(-85, 85), grain.uniform(-85, 85)), grain.uniform(0.1, 0.3),
                      grain.choice(((1, 1, 0.97), (0.58, 0.58, 0.62))), 0.22)
        for _ in range(130):        # small old craters, each with one bright and one dark wall
            (a, b), size = at(grain.uniform(-80, 80), grain.gauss(-25, 32)), grain.uniform(8, 26)
            self.disc(a, b, size / 1000, (0.45, 0.45, 0.50), 0.35)
            self.disc(a + size / 2500, b, size / 1200, (0.97, 0.96, 0.92), 0.55)
        c.push_group()              # together, so seas that touch don't get darker where they meet
        for east, north, size in SEAS:
            for _ in range(8):      # each is a few smaller patches, so its shores are uneven
                far, way = size * grain.uniform(0.1, 0.8), grain.uniform(0, 2 * math.pi)
                a, b = at(east + far * math.cos(way), north + far * math.sin(way))
                c.save()
                c.translate(a, b)
                c.rotate(math.atan2(b, a))
                c.scale(max(math.sqrt(max(1 - a * a - b * b, 0)), 0.2), 1)   # flatter at the edge
                self.halo(0, 0, math.radians(size) * grain.uniform(0.7, 1.15), (0.36, 0.38, 0.45),
                          0.6)
                c.restore()
        c.pop_group_to_source()
        c.paint_with_alpha(0.78)
        for east, north, size, reach in CRATERS:
            a, b = at(east, north)
            for _ in range(reach // 2 + 10):
                way, far = grain.uniform(0, 2 * math.pi), math.radians(reach) * grain.random()
                ray = cairo.LinearGradient(a, b, a + far * math.cos(way), b + far * math.sin(way))
                ray.add_color_stop_rgba(0, 1, 1, 0.97, 0.28)
                ray.add_color_stop_rgba(1, 1, 1, 0.97, 0)
                c.move_to(a, b)
                c.line_to(a + far * math.cos(way), b + far * math.sin(way))
                c.set_line_width(0.016)
                c.set_source(ray)
                c.stroke()
            self.halo(a, b, math.radians(size) * 2.2, (1, 1, 0.98), 0.8)
            self.disc(a, b, math.radians(size) * 0.4, (0.70, 0.70, 0.72), 0.8)
        rim = cairo.RadialGradient(0, 0, 0.55, 0, 0, 1)
        rim.add_color_stop_rgba(0, 0.2, 0.22, 0.32, 0)
        rim.add_color_stop_rgba(1, 0.2, 0.22, 0.32, 0.55)
        c.set_source(rim)
        c.paint()

    # ----- the solar system -----

    def solar_system(self):
        """Every planet where it is today, seen from above the sun's north pole.

        Directions are real. Distances aren't: Neptune is 78 times as far out as Mercury.
        """
        c, x, y, view = self.c, SYSTEM_X, SYSTEM_Y, self.s["sky"]

        def at(radius, degrees):            # everything circles counterclockwise
            turn = math.radians(-degrees)
            return x + radius * math.cos(turn), y + radius * math.sin(turn)

        # Dark glass behind it, like the clock's, so the names are easy to read.
        glass = cairo.RadialGradient(x, y, 0, x, y, 250)
        for spot, alpha in ((0, 0.45), (0.75, 0.38), (1, 0)):
            glass.add_color_stop_rgba(spot, *BACK, alpha)
        self.arc(x, y, 250, 0, 360)
        c.set_source(glass)
        c.fill()

        places = {name: (radius, view["system"][name]) for name, radius in RINGS.items()}
        # Ceres is in the Belt. The real Eros isn't: its path runs between Earth's and Mars's,
        # and a little beyond, so it's placed by its distance today.
        eros = RINGS["Earth"] + (RINGS["Mars"] - RINGS["Earth"]) * (view["eros"] - 1) / 0.524
        places["Ceres"] = sum(BELT) / 2, view["system"]["Ceres"]
        places["Eros"] = min(eros, BELT[0]), view["system"]["Eros"]
        places["The Ring"] = GATE
        marks = {}
        for name, place in places.items():
            size = 15 if name == "Earth" else 9 if name == "The Ring" else self.reach(name)
            marks[name] = *at(*place), size, self.words_width(name, 17 if name == "Earth" else 15)
        taken = [*self.year_rim(at), (x - 17, y - 17, x + 17, y + 17)]
        # Names also keep off the bright part of each trail, and the line from Earth to the edge.
        busy = [at(radius, places[name][1] - n * 750 / radius) for name, radius in RINGS.items()
                for n in range(1, 5)] + [at(n, places["Earth"][1]) for n in range(88, 188, 8)]
        taken += [(a - 3, b - 3, a + 3, b + 3) for a, b in busy]
        spots = self.name_spots(marks, taken, lambda box: max(
            0, *(math.hypot(a - x, b - y) - 206 for a in box[::2] for b in box[1::2])))

        self.halo(x, y, 90, GOLD, 0.16)
        haze = cairo.RadialGradient(x, y, BELT[0] - 3, x, y, BELT[1] + 3)
        for spot, alpha in ((0, 0), (0.5, 0.17), (1, 0)):
            haze.add_color_stop_rgba(spot, 0.85, 0.70, 0.52, alpha)
        self.arc(x, y, sum(BELT) / 2, 0, 360)
        c.set_line_width(BELT[1] - BELT[0] + 6)
        c.set_source(haze)
        c.stroke()
        c.save()
        c.rectangle(x - RIM, y - RIM, 2 * RIM, 2 * RIM)
        c.clip()
        c.push_group()
        self.asteroid_belt(at)
        for name, radius in RINGS.items():
            self.arc(x, y, radius, 0, 360)
            c.set_line_width(0.9)
            self.color(LILAC, 0.5 - radius / 900)
            c.stroke()
            self.planet_trail(at, *places[name], LOOKS[name][1])
        c.set_operator(cairo.OPERATOR_DEST_OUT)     # break the lines behind each name
        for left, top, right, bottom in (spot[0] for spot in spots.values()):
            c.rectangle(left - 3, top - 1, right - left + 6, bottom - top + 2)
            self.color(WHITE, 0.85)
            c.fill()
        c.pop_group_to_source()
        c.paint()
        c.restore()

        self.sun_ball(x, y)
        for name, (px, py, size, _) in marks.items():
            box, away = spots[name]
            rgb = {"Earth": CYAN, "The Ring": mix(PROTO, WHITE, 0.45)}.get(name, WHITE)
            if away > 5:
                self.leader(px, py, size, box, rgb)
            if name == "The Ring":
                self.ring_gate(px, py)
            elif name != "Earth":
                self.globe(name, px, py, sun=math.atan2(y - py, x - px))
            self.text(name, box[0], box[3] - 1, 17 if name == "Earth" else 15, rgb, align=0,
                      font=LABEL_FONT)
        self.home_planet(at, *marks["Earth"][:2])
        self.label("The solar system today", x, 542, WHITE, align=0.5, size=14)
        self.text(f"Each tick is a day of {time.localtime(view['now']).tm_year}, lit up to today",
                  x, 563, 14, LILAC)

    def year_rim(self, at):
        """A tick for each day, where Earth is that day. They light up as the year passes.

        Returns the boxes that the names of the months take up.
        """
        c, today = self.c, time.localtime(self.s["sky"]["now"])
        lit, coming, middles, boxes = [], [], [], []
        for day in range(366):
            when = time.mktime((today.tm_year, 1, 1 + day, 12, 0, 0, 0, 0, -1))
            date, angle = time.localtime(when), sky.around_sun("Earth", when)[0]
            if date.tm_year == today.tm_year:       # most years don't have a day 366
                (lit if day < today.tm_yday else coming).append((angle, date.tm_mday == 1))
                if date.tm_mday == 15:
                    middles.append((angle, date))
        for days, rgb, alpha in ((coming, LILAC, 0.30), (lit, CYAN, 0.85)):
            for angle, first in days:
                c.move_to(*at(RIM, angle))
                c.line_to(*at(RIM - (11 if first else 5), angle))
            c.set_line_width(0.9)
            self.color(rgb, alpha)
            c.stroke()
        for angle, date in middles:
            slant = abs(math.cos(math.radians(angle)))      # words are wider than they're tall
            a, b = at(RIM - 14 - 10 * slant, angle)
            this = date.tm_mon == today.tm_mon
            wide = self.label(time.strftime("%b", date), a, b + 4.7, CYAN if this else LILAC,
                              1 if this else 0.75, align=0.5)
            boxes.append((a - wide / 2, b - 5, a + wide / 2, b + 5))
        return boxes

    def asteroid_belt(self, at):
        """The asteroid belt: dust, thicker in the middle, with a few bigger rocks."""
        rocks, middle, wide = random.Random(11), sum(BELT) / 2, (BELT[1] - BELT[0]) / 2
        for n in range(1100):
            far = middle + rocks.gauss(0, 0.45) * wide
            big = n % 36 == 0
            self.disc(*at(far, rocks.uniform(0, 360)),
                      rocks.uniform(0.9, 1.4) if big else rocks.uniform(0.25, 0.7),
                      rocks.choice(((0.88, 0.76, 0.60), (0.72, 0.68, 0.68), (0.95, 0.88, 0.76))),
                      rocks.uniform(0.6, 0.9) if big else rocks.uniform(0.2, 0.65))

    def planet_trail(self, at, radius, angle, rgb):
        """A tapered streak behind a planet, showing which way it's going."""
        sweep, edges = min(math.degrees(95 / radius), 110), []
        for side in (1, -1):
            edges += [(radius + side * 1.5 * (1 - n / 24), angle - sweep * n / 24)
                      for n in range(25)][::side]
        self.c.new_path()
        for spot in edges:
            self.c.line_to(*at(*spot))
        fade = cairo.LinearGradient(*at(radius, angle), *at(radius, angle - sweep))
        fade.add_color_stop_rgba(0, *rgb, 0.95)
        fade.add_color_stop_rgba(0.4, *rgb, 0.4)
        fade.add_color_stop_rgba(1, *rgb, 0)
        self.c.set_source(fade)
        self.c.fill()

    def sun_ball(self, x, y):
        self.halo(x, y, 44, GOLD, 0.45)
        self.halo(x, y, 27, mix(GOLD, WHITE, 0.4), 0.9)
        ball = cairo.RadialGradient(x, y, 0, x, y, 11)
        ball.add_color_stop_rgba(0, 1, 1, 1, 1)
        ball.add_color_stop_rgba(0.6, *mix(GOLD, (1, 1, 1), 0.7), 1)
        ball.add_color_stop_rgba(1, *GOLD, 1)
        self.c.new_path()
        self.c.arc(x, y, 11, 0, 2 * math.pi)
        self.c.set_source(ball)
        self.c.fill()

    def ring_gate(self, x, y):
        """The Ring: a thin bright hoop, open to somewhere else."""
        self.halo(x, y, 24, PROTO, 0.55)
        self.c.save()
        self.c.translate(x, y)
        self.c.rotate(0.45)
        self.c.scale(0.5, 1)
        self.halo(0, 0, 10, mix(PROTO, BACK, 0.7), 1)
        self.arc(0, 0, 10, 0, 360)
        self.c.restore()
        self.glow(1.1, mix(PROTO, WHITE, 0.55))

    def home_planet(self, at, x, y):
        """Earth, with its moon, framed as the place you're looking from and tied to today."""
        angle = self.s["sky"]["system"]["Earth"]
        self.halo(x, y, 34, CYAN, 0.35)
        # The line to today stops short when the name of the month is in the way.
        day = time.localtime(self.s["sky"]["now"]).tm_mday
        end = RIM - (36 if abs(day - 15) <= 6 else 15)
        self.connect(at(RINGS["Earth"] + 17, angle), at(end, angle), CYAN, 0.45)
        self.halo(*at(RIM - 6, angle), 15, CYAN, 0.6)
        self.connect(at(RIM - 13, angle), at(RIM + 1, angle), WHITE, 1, 1.6)
        self.arc(x, y, 12, 0, 360)
        self.c.set_line_width(0.8)
        self.color(WHITE, 0.35)
        self.c.stroke()
        self.globe("Earth", x, y, sun=math.atan2(SYSTEM_Y - y, SYSTEM_X - x))
        turn = math.radians(-self.s["sky"]["moon"])
        self.disc(x + 12 * math.cos(turn), y + 12 * math.sin(turn), 2, WHITE)
        self.brackets(x - 16, y - 16, 32, 32, 6)

    # ----- the row of message and flight times -----

    def distances(self):
        """How long a radio message and a ship would take to reach each place right now."""
        far = self.s["sky"]["far"]
        names = sorted(far, key=far.get)
        first, right = LEFT + 104, WIDTH - 480
        step = (right - first) / len(names)
        for y, words in ((0, "From Earth"), (20, "Message"), (39, "Flight at 1/3 g")):
            self.text(words, LEFT, TABLE_Y + y, 14, LILAC, align=0, font=LABEL_FONT)
        line_from = LEFT + self.words_width("From Earth", 14)
        for n, name in enumerate(names):
            x = first + step * n
            # A line runs on from the nearest place to the farthest.
            self.connect((line_from + 7, TABLE_Y - 5), (x - 7, TABLE_Y - 5), LILAC, 0.3)
            self.globe(name, x + 6, TABLE_Y - 5, 0.5)
            line_from = x + 20 + self.text(name, x + 20, TABLE_Y, 14, LILAC, align=0,
                                           font=LABEL_FONT)
            for y, seconds, alpha in ((20, sky.signal_time(far[name]), 0.95),
                                      (39, sky.flight_time(far[name]), 0.7)):
                self.text(sky.span_text(seconds), x + 20, TABLE_Y + y, 14, WHITE, alpha, align=0,
                          room=step - 22, font=LABEL_FONT)

    # ----- the sky from where you are -----

    def sky_map(self):
        """The sky as you'd see it, turning from one side of the horizon to the other."""
        view = self.s["sky"]
        left, top, width, height = MAP
        ground, here = top + height, view["view"] is not None
        self.heading("The sky right now" if not here or view["live"] else
                     f"Tonight's sky at {sky.clock_text(view['view'])}", left, SKY_Y, width)
        self.horizon()
        if not here:
            self.text("Set a city to see its planets here", left + width / 2, top + 66, 15, WHITE,
                      0.9)
            return
        middle = 0 if view["south"] else 180    # face the side the planets cross

        def across(azimuth):
            return left + width * ((azimuth - middle + 180) % 360) / 360

        taken = self.sky_scales(across)
        marks, words = {}, {}
        for item in view["bodies"]:
            name = item["name"]
            words[name] = f"{item['height']:.0f}°"
            marks[name] = (across(item["azimuth"]), ground - height * item["height"] / 90,
                           8 if name == "Moon" else self.reach(name, 0.65),
                           self.words_width(f"{name} {words[name]}", 14))
        taken += [(x - 3, y, x + 3, ground) for x, y, _, _ in marks.values()]     # drop lines
        spots = self.name_spots(marks, taken, lambda box: max(
            0, left - box[0], box[2] - left - width, top - 6 - box[1], box[3] - ground + 2))
        for x, y, _, _ in marks.values():       # each drops to its direction on the compass
            self.connect((x, y), (x, ground + 9), CYAN, 0.55)
        for name, (x, y, size, _) in marks.items():
            box, away = spots[name]
            if away > 5:
                self.leader(x, y, size, box, LILAC)
            if name == "Moon":
                self.moon_disc(x, y, size, view["angle"], view["south"])
            else:
                self.globe(name, x, y, 0.65)
            used = self.text(name + " ", box[0], box[3] - 1, 14, WHITE, align=0, font=LABEL_FONT)
            self.text(words[name], box[0] + used, box[3] - 1, 14, LILAC, align=0, font=LABEL_FONT)
        if not view["bodies"]:
            self.text("No moon or bright planets up", left + width / 2, top + 66, 15, WHITE, 0.9)
        for n, (name, when) in enumerate(view["later"][:int(width // 100)]):
            x = left + min(width / 3, 115) * n
            self.text(name, x, ground + 45, 14, LILAC, align=0, font=LABEL_FONT)
            self.text(f"rises {sky.clock_text(when)}", x, ground + 62, 14, WHITE, 0.85, align=0,
                      font=LABEL_FONT)

    def horizon(self):
        """The ground line, with a soft glow along it."""
        left, top, width, height = MAP
        c, ground = self.c, top + height
        for tall, clip, rgb, alpha in ((height, top, BLUE, 0.36), (46, top, CYAN, 0.26),
                                       (12, top, CYAN, 0.35), (28, ground, BLUE, 0.20)):
            c.save()
            c.rectangle(left, clip, width, height)
            c.clip()
            c.translate(left + width / 2, ground)
            c.scale(width / 2, tall)
            self.halo(0, 0, 1, rgb, alpha)
            c.restore()
        self.fading_line(left, left + width, ground, CYAN, 0.9, 1.2)

    def sky_scales(self, across):
        """Compass along the ground and height up the side. Returns the boxes the words take up."""
        left, _, width, height = MAP
        c, ground, boxes = self.c, MAP[1] + height, []
        for degrees in range(0, 360, 5):
            x = across(degrees)
            c.move_to(x, ground + 3)
            c.line_to(x, ground + (9 if degrees % 45 == 0 else 6))
        for high in range(10, 91, 10):
            y = ground - height * high / 90
            c.move_to(left + width, y + height / 9)
            c.line_to(left + width, y)
            c.line_to(left + width - (9 if high % 30 == 0 else 5), y)
        c.set_line_width(0.8)
        self.color(LILAC, 0.5)
        c.stroke()
        for n, name in enumerate(sky.COMPASS):
            x, main = across(n * 45), len(name) == 1
            if x > left:
                up = cairo.LinearGradient(0, ground, 0, ground - height * 0.8)
                up.add_color_stop_rgba(0, *CYAN, 0.30)
                up.add_color_stop_rgba(1, *CYAN, 0)
                c.move_to(x, ground)
                c.line_to(x, ground - height * 0.8)
                c.set_line_width(0.8)
                c.set_source(up)
                c.stroke()
            for spot in (x, x + width) if x == left else (x,):
                self.text(name, spot, ground + 23, 14 if main else 13, WHITE if main else LILAC,
                          1 if main else 0.9, font=LABEL_FONT)
        for high in (30, 60):
            y = ground - height * high / 90
            self.fading_line(left + 14, left + width - 6, y, LILAC, 0.28, 0.8)
            wide = self.text(f"{high}°", left, y + 4.5, 13, LILAC, 0.8, align=0, font=LABEL_FONT)
            boxes.append((left, y - 6, left + wide, y + 6))
        return boxes

    # ----- what's coming up -----

    def events(self):
        """The next few things to look forward to. The soonest is the brightest."""
        view, x, width = self.s["sky"], SKY_X, min(MAP[2], 560)     # dates stay near their events
        self.heading("Coming up", x, EVENTS_Y, MAP[2])
        for n, item in enumerate(view["events"][:4]):
            y = EVENTS_Y + 29 + (n and 11 + n * 41)
            alpha = (1, 0.95, 0.9, 0.85)[n]
            if n:
                self.connect((x + 5, before + 3), (x + 5, y - 13), LILAC, 0.3)
            before = y
            self.event_mark(x + 5, y - 5, not n)
            date = sky.date_text(item["time"], view["now"])
            used = self.text(date, x + width, y, 14 if n else 15, LILAC if n else CYAN, alpha,
                             align=1, font=LABEL_FONT)
            self.text(item["title"], x + 22, y, 15 if n else 17, WHITE, alpha, align=0,
                      room=width - used - 28, font=LABEL_FONT)
            self.text(item["detail"], x + 22, y + (17 if n else 20), 14, LILAC,
                      alpha, align=0, room=width - 22, font=LABEL_FONT)

    def event_mark(self, x, y, bright):
        if bright:
            self.halo(x, y, 14, CYAN, 0.6)
        self.c.new_path()
        for px, py in ((0, -4.5), (4.5, 0), (0, 4.5), (-4.5, 0)):
            self.c.line_to(x + px, y + py)
        self.c.close_path()
        self.c.set_line_width(1)
        self.color(CYAN if bright else LILAC, 1 if bright else 0.7)
        if bright:
            self.c.fill_preserve()
        self.c.stroke()


# ---------- Drawing: all of it ----------

class Drawing(Space, Dial, Ship, Sky):
    """The whole panel, in parts, by how often each one changes.

    The first ones can be as rich as they like. The last has to stay simple.
    """

    def draw(self):
        """All of it at once, for a sample picture."""
        for part in (self.background, self.protomolecule, self.scene, self.controls, self.meters,
                     self.dial_second, self.dial_beat):
            part()

    def scene(self):
        """What changes about once a minute, and never reacts to the mouse."""
        self.in_dial(self.reactor)
        self.forecast()
        if self.s["sky"]:
            self.moon()
            self.solar_system()
            self.distances()
            self.sky_map()
            self.events()

    def controls(self):
        """Everything you can click."""
        self.theme_dots()
        self.music()
        self.buttons()
        self.credit()
        self.backup()

    def meters(self):
        """The live numbers, redrawn every second. Stays inside METERS."""
        self.gauges()
        self.network()

    def dial_second(self):
        """The part of the dial that changes every second. Stays inside DIAL."""
        self.in_dial(self.ticks)

    def dial_beat(self):
        """The parts of the dial that sweep, redrawn several times a second."""
        self.in_dial(self.orbits)


def sample_state():
    """Made-up numbers for sample pictures."""
    # A public landmark, not anyone's home: Greenwich Observatory.
    os.environ["TZ"] = "Europe/London"
    time.tzset()
    place, moment = sky.Place(51.48, 0.0), 1777930958.4
    return {"now": time.localtime(moment), "hover": None, "clock": clock(moment), "glow": 0.0,
            "sky": {**sky.tonight(place, moment), "now": moment,
                    "events": sky.highlights(sky.coming_up(place, moment))},
            "weather": {"degrees": "54°", "text": "Partly cloudy", "clouds": 40, "days": [
                {"time": moment - 81000 + n * 86400, "code": code, "high": high, "low": low,
                 "rain": rain} for n, (code, high, low, rain) in enumerate(
                     ((2, 61, 48, 10), (63, 57, 46, 80), (0, 64, 47, 5), (95, 66, 52, 60)))]},
            "backup": {"last": moment - 12 * 86400, "due": moment + 79 * 86400,
                       "overdue": False, "unfinished": 0}, "cpu": 0.34, "memory": 0.58,
            "disk": 0.4, "free": 512 * 1024**3, "battery": 0.15, "charging": False,
            "buttons": dict.fromkeys(tools.SLOTS), "drives": ["Sample Drive"],
            "down": 2_400_000, "up": 180_000,
            "music": {"title": "A Made-Up Song With a Long Title", "artist": "Sample Artist",
                      "playing": True}}


def sample_picture(path, theme="Deep space", **changes):
    use_theme(theme)
    state = {**sample_state(), **changes}
    arrange(1962, 1308)
    sharp = SIZE * 1.4
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, round(WIDTH * sharp), round(HEIGHT * sharp))
    c = cairo.Context(surface)
    c.scale(sharp, sharp)
    # Stands in for a wallpaper with bright and dark parts.
    wallpaper = cairo.LinearGradient(0, 0, WIDTH, HEIGHT)
    wallpaper.add_color_stop_rgb(0, 0.85, 0.9, 0.95)
    wallpaper.add_color_stop_rgb(0.5, 0.35, 0.45, 0.6)
    wallpaper.add_color_stop_rgb(1, 0.1, 0.13, 0.2)
    c.set_source(wallpaper)
    c.paint()
    Drawing(c, state).draw()
    surface.write_to_png(path)


# ---------- The window ----------

def load_gtk():
    """Bring in the window system. Sample pictures and --city work without it."""
    global Gdk, Gio, GLib, Gtk, GtkLayerShell
    os.environ["GDK_BACKEND"] = "wayland"
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        gi.require_version("GtkLayerShell", "0.1")
        gi.require_foreign("cairo")
        from gi.repository import Gdk, Gio, GLib, Gtk, GtkLayerShell
    except (ImportError, ValueError) as err:
        sys.exit(f"The widget couldn't start: {err}\n"
                 "If its add-ons aren't installed yet, run:\n"
                 "  sudo apt install gir1.2-gtklayershell-0.1 python3-gi-cairo")


class Music:
    """Whatever is playing, through the controls every Linux player shares."""
    PLAYER = "org.mpris.MediaPlayer2"

    def __init__(self):
        self.playing = None     # the player that the buttons control

    @staticmethod
    def ask(name, path, interface, method, values=None, reply=None):
        return Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
            name, path, interface, method, values, GLib.VariantType(reply) if reply else None,
            Gio.DBusCallFlags.NO_AUTO_START, 1000, None)

    def find(self):
        try:
            names = self.ask("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "ListNames",
                             reply="(as)").unpack()[0]
        except (GLib.Error, TypeError):
            return None
        best = player = None
        for name in sorted(n for n in names if n.startswith(self.PLAYER + ".")):
            try:
                info = self.ask(name, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties",
                                "GetAll", GLib.Variant("(s)", (self.PLAYER + ".Player",)),
                                "(a{sv})").unpack()[0]
            except (GLib.Error, TypeError):
                continue
            status, data = info.get("PlaybackStatus"), info.get("Metadata") or {}
            if status not in ("Playing", "Paused"):
                continue
            song = {"title": str(data.get("xesam:title") or ""), "playing": status == "Playing",
                    "artist": ", ".join(data.get("xesam:artist") or [])}
            if best is None or (song["playing"] and not best["playing"]):
                best, player = song, name
        self.playing = player
        return best

    def press(self, action):
        if self.playing:
            try:
                self.ask(self.playing, "/org/mpris/MediaPlayer2", self.PLAYER + ".Player", action)
            except GLib.Error:
                pass


class Pane:
    """One see-through window: the whole widget, or a small part that changes often.

    Any change makes the desktop copy the whole window it's in. So the parts that keep
    changing get little windows on top, and the big one is left alone.
    """

    def __init__(self, app, draw, box=None):
        self.box, self.left, self.top = box, 0, 0
        self.window = window = Gtk.ApplicationWindow(application=app, title="Tools widget")
        window.set_app_paintable(True)
        visual = window.get_screen().get_rgba_visual()
        if visual:
            window.set_visual(visual)
        GtkLayerShell.init_for_window(window)
        GtkLayerShell.set_namespace(window, "tools-widget")
        GtkLayerShell.set_layer(window, GtkLayerShell.Layer.BOTTOM)
        for side in ("TOP", "LEFT") if box else ("TOP", "LEFT", "RIGHT"):
            GtkLayerShell.set_anchor(window, getattr(GtkLayerShell.Edge, side), True)
        GtkLayerShell.set_exclusive_zone(window, -1)    # reach the edge, behind any panel
        display = Gdk.Display.get_default()
        self.monitor = display.get_primary_monitor() or display.get_monitor(0)
        GtkLayerShell.set_monitor(window, self.monitor)
        self.area = Gtk.DrawingArea()
        self.area.connect("draw", lambda _area, c: draw(c))
        window.add(self.area)
        if box:
            window.input_shape_combine_region(cairo.Region())   # clicks go to the big window
            self.fit()

    def fit(self):
        """Put a small pane over its part of the layout."""
        x, y, width, height = (n * SIZE for n in self.box)
        self.left, self.top = int(x), int(y)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.LEFT, self.left)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.TOP, self.top)
        self.area.set_size_request(math.ceil(width) + 1, math.ceil(height) + 1)
        self.window.resize(1, 1)        # as small as the drawing allows

    def scale(self, c):
        """Switch from pixels to the layout's own units."""
        c.translate(-self.left, -self.top)
        c.scale(SIZE, SIZE)

    def picture(self, c, draw):
        """A finished picture the size of this pane, to reuse."""
        picture = c.get_target().create_similar(
            cairo.CONTENT_COLOR_ALPHA, self.area.get_allocated_width(),
            self.area.get_allocated_height())
        inside = cairo.Context(picture)
        self.scale(inside)
        draw(inside)
        return picture

    def redraw(self):
        self.area.queue_draw()


def paste(c, picture=None):
    """Replace what's there, see-through parts included."""
    c.save()
    c.set_operator(cairo.OPERATOR_SOURCE)
    c.set_source_rgba(0, 0, 0, 0)
    if picture:
        c.set_source_surface(picture, 0, 0)
    c.paint()
    c.restore()


class Widget:
    def __init__(self):
        self.sensors, self.music = Sensors(), Music()
        self.state = {**self.sensors.read(), "now": time.localtime(), "hover": None, "music": None,
                      "sky": None, "backup": None, "glow": 0.0, "buttons": tools.buttons(),
                      "weather": {"text": "Loading weather"}}
        self.spots = []
        self.kept = {}          # finished pictures of the parts that rarely change

    def activate(self, app):
        if app.get_windows():
            return
        if not GtkLayerShell.is_supported():
            print("This desktop can't pin widgets.", file=sys.stderr)
            return
        # Windows stack in the order they open, so the big one goes first.
        self.big = Pane(app, self.draw_big)
        area = self.big.area
        area.set_size_request(1, round(self.big.monitor.get_geometry().height * SHARE))
        area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK
                        | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        area.connect("button-press-event", self.on_click)
        area.connect("motion-notify-event", self.on_move)
        area.connect("leave-notify-event", self.on_move)
        area.connect("size-allocate", self.fit)
        area.connect("notify::scale-factor", self.fit)
        self.big.window.show_all()
        self.meters = Pane(app, self.draw_meters, METERS)
        self.dial = Pane(app, self.draw_dial, DIAL)
        self.fit()
        self.meters.window.show_all()
        self.dial.window.show_all()
        GLib.timeout_add(1000 // BEATS, self.beat)
        threading.Thread(target=self.watch, daemon=True).start()

    def fit(self, *_):
        """Follow the screen if its size or scale changes."""
        height = self.big.monitor.get_geometry().height
        arrange(self.big.area.get_allocated_width(), height)
        self.big.area.set_size_request(1, round(height * SHARE))
        if hasattr(self, "dial"):
            self.meters.fit()
            self.dial.fit()
        self.redraw()

    def redraw(self):
        """Start over, for a new size or new colors."""
        self.kept.clear()
        for pane in (self.big, self.meters, self.dial) if hasattr(self, "dial") else (self.big,):
            pane.redraw()

    def keep(self, pane, c, part):
        """The finished picture of one part, drawn again only if it was thrown away."""
        if part not in self.kept:
            self.kept[part] = pane.picture(
                c, lambda inside: getattr(Drawing(inside, self.state), part)())
        return self.kept[part]

    def draw_big(self, c):
        paste(c, self.keep(self.big, c, "background"))
        c.save()
        self.big.scale(c)
        Drawing(c, self.state).protomolecule()
        c.restore()
        c.set_source_surface(self.keep(self.big, c, "scene"), 0, 0)
        c.paint()
        self.big.scale(c)
        drawing = Drawing(c, self.state)
        drawing.controls()
        self.spots = drawing.spots

    def draw_meters(self, c):
        paste(c)
        self.meters.scale(c)
        Drawing(c, self.state).meters()

    def draw_dial(self, c):
        paste(c, self.keep(self.dial, c, "dial_second"))
        self.dial.scale(c)
        self.state["clock"] = clock(time.time())
        Drawing(c, self.state).dial_beat()

    def beat(self):
        now, before = time.localtime(), self.state["now"]
        if now[:6] != before[:6]:
            self.state.update(self.sensors.read(), now=now)
            self.kept.pop("dial_second", None)
            self.meters.redraw()
            if now[:5] != before[:5]:
                self.kept.pop("scene", None)
                self.big.redraw()
            # Starts at 60% busy. It grows and fades over several seconds, and settles once
            # it's close, so a jumpy processor doesn't keep it redrawing.
            goal, glow = min(max((self.state["cpu"] - 0.6) / 0.4, 0), 1), self.state["glow"]
            if abs(goal - glow) > 0.15 or goal in (0, 1):
                self.put("glow", glow + min(max(goal - glow, -0.12), 0.12))
        self.dial.redraw()
        return GLib.SOURCE_CONTINUE

    def put(self, name, value):
        """Take in something new, and redraw the big window only if it really changed."""
        if self.state[name] != value:
            self.state[name] = value
            if name in ("sky", "weather"):
                self.kept.pop("scene", None)
            self.big.redraw()

    def watch(self):
        """Slow jobs live here, on their own, so the clock never freezes."""
        next_weather, last_place, next_sky, events, events_day = 0, None, 0, [], None
        weather = self.state["weather"]
        while True:
            GLib.idle_add(self.put, "music", self.music.find())
            GLib.idle_add(self.put, "buttons", tools.buttons())
            place = settings()
            if time.monotonic() >= next_sky or place != last_place:
                next_sky = time.monotonic() + 60
                here, moment = sky.saved_place(), time.time()
                day = time.localtime(moment)[:4], place     # events are redone every hour
                if day != events_day:
                    events, events_day = sky.highlights(sky.coming_up(here, moment)), day
                GLib.idle_add(self.put, "backup", backup_reminder.check()
                              if backup_reminder.in_use() else None)
                GLib.idle_add(self.put, "sky",
                              {**sky.tonight(here, moment), "now": moment, "events": events})
            if time.monotonic() >= next_weather or place != last_place:
                last_place = place
                try:
                    weather, wait = get_weather(), 1800
                except (OSError, ValueError, KeyError, TypeError):
                    # Keep the last forecast on show until the connection is back.
                    weather = {**weather, "degrees": None, "text": "Weather offline"}
                    wait = 120
                next_weather = time.monotonic() + wait
                GLib.idle_add(self.put, "weather", weather)
            time.sleep(2)

    def action_at(self, x, y):
        x, y = x / SIZE, y / SIZE
        return next((action for left, top, width, height, action in self.spots
                     if left <= x < left + width and top <= y < top + height), None)

    def on_move(self, area, event):
        hover = (None if event.type == Gdk.EventType.LEAVE_NOTIFY
                 else self.action_at(event.x, event.y))
        if hover != self.state["hover"]:
            area.get_window().set_cursor(Gdk.Cursor.new_from_name(
                area.get_display(), "pointer" if hover else "default"))
            self.put("hover", hover)

    def on_click(self, _area, event):
        action = self.action_at(event.x, event.y)
        if event.type != Gdk.EventType.BUTTON_PRESS or event.button not in (1, 3) or not action:
            return
        kind, name = action
        if event.button == 3:       # a right-click only does something on the four buttons
            if kind == "tool":
                self.launch("cosmic-term", "--", str(HERE / "tools.py"), "--pause", "buttons", name)
        elif kind == "music":
            threading.Thread(target=self.music.press, args=(name,), daemon=True).start()
        elif kind == "theme":
            use_theme(name)
            self.redraw()
            try:
                THEME_FILE.write_text(name + "\n")
            except OSError as err:
                print(f"Couldn't save the colors: {err}", file=sys.stderr)
        elif kind == "backup":
            self.launch("flatpak", "run", "org.gnome.World.PikaBackup")
        elif kind == "credit":
            self.launch("xdg-open", "https://open-meteo.com/")
        else:
            self.launch("cosmic-term", "--", str(HERE / "tools.py"), "--pause", name)

    @staticmethod
    def launch(*command):
        try:
            subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as err:
            print(f"Couldn't open it: {err}", file=sys.stderr)


def show():
    load_gtk()
    try:
        use_theme(THEME_FILE.read_text().strip())
    except (OSError, ValueError):
        pass
    app = Gtk.Application(application_id=APP_ID)
    app.connect("activate", Widget().activate)
    stop = Gio.SimpleAction.new("quit", None)
    stop.connect("activate", lambda *_: app.quit())
    app.add_action(stop)
    return app.run()


def close():
    done = subprocess.run(
        ["gdbus", "call", "--session", "--dest", APP_ID, "--object-path",
         "/" + APP_ID.replace(".", "/"), "--method", "org.gtk.Actions.Activate",
         "quit", "[]", "{}"], capture_output=True)
    print("Closed." if done.returncode == 0 else "It wasn't open.")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--city", help="choose the city for the weather")
    parser.add_argument("--quit", action="store_true", help="close the widget")
    parser.add_argument("--picture", metavar="FILE", help="save a sample picture")
    args = parser.parse_args()
    if args.picture:
        return sample_picture(args.picture)
    if args.quit:
        return close()
    if args.city:
        try:
            return choose_city(args.city)
        except OSError as err:
            sys.exit(f"Couldn't reach the weather service: {err}")
    return show()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped.")
