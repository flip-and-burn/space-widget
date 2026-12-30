#!/usr/bin/env python3
"""Tonight's sky where you are: sun, moon, planets and what's coming up.

  sky.py                 a report for the city set in the widget
  sky.py --at LAT LON    a report for somewhere else, such as --at 51.5 0

Everything is worked out on this computer. Nothing is looked up or sent.
Times are good to a few minutes, and positions to a fraction of a degree. The
desktop widget uses this file too.
"""
import argparse
import json
import math
import sys
import time
from math import asin, atan2, cos, degrees, hypot, radians, sin, sqrt
from pathlib import Path

SETTINGS = Path.home() / ".config/tools-widget.json"
HOUR, DAY = 3600, 86400
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
PLANETS = {
    # node, tilt, perihelion, size, stretch, position: each a value and its daily change
    "Mercury": ((48.3313, 3.24587e-5), (7.0047, 5e-8), (29.1241, 1.01444e-5), 0.387098,
                (0.205635, 5.59e-10), (168.6562, 4.0923344368)),
    "Venus": ((76.6799, 2.46590e-5), (3.3946, 2.75e-8), (54.8910, 1.38374e-5), 0.723330,
              (0.006773, -1.302e-9), (48.0052, 1.6021302244)),
    "Mars": ((49.5574, 2.11081e-5), (1.8497, -1.78e-8), (286.5016, 2.92961e-5), 1.523688,
             (0.093405, 2.516e-9), (18.6021, 0.5240207766)),
    "Jupiter": ((100.4542, 2.76854e-5), (1.3030, -1.557e-7), (273.8777, 1.64505e-5), 5.20256,
                (0.048498, 4.469e-9), (19.8950, 0.0830853001)),
    "Saturn": ((113.6634, 2.38980e-5), (2.4886, -1.081e-7), (339.3939, 2.97661e-5), 9.55475,
               (0.055546, -9.499e-9), (316.9670, 0.0334442282)),
}
# Too faint to see without a telescope, so only the map of the solar system has these.
ALL_PLANETS = {
    **PLANETS,
    "Uranus": ((74.0005, 1.3978e-5), (0.7733, 1.9e-8), (96.6612, 3.0565e-5), 19.18171,
               (0.047318, 7.45e-9), (142.5905, 0.011725806)),
    "Neptune": ((131.7806, 3.0173e-5), (1.7700, -2.55e-7), (272.8461, -6.027e-6), 30.05826,
                (0.008606, 2.15e-9), (260.2471, 0.005995147)),
}
# Two asteroids from The Expanse, with orbits from NASA's Jet Propulsion Laboratory.
# These drift slowly, so they're good for a decade or two.
ASTEROIDS = {
    "Ceres": ((80.2486, 3.82e-5), (10.5880, 0), (73.2942, 0), 2.765553,
              (0.079692, 0), (4.8813, 0.2143044506)),
    "Eros": ((304.2680, 3.82e-5), (10.8285, 0), (178.9181, 0), 1.458244,
             (0.222878, 0), (57.4438, 0.5597046347)),
}
ORBITS = {**ALL_PLANETS, **ASTEROIDS}
LIGHT = 499.005         # seconds for light to cross the distance from Earth to the sun
THRUST = 9.81 / 3       # the ship's constant push, a third of Earth's gravity
# name, where the sun is at the peak, meteors an hour at best, where they come from
SHOWERS = (("Quadrantid", 283.15, 80, 230, 49), ("Lyrid", 32.32, 18, 271, 34),
           ("Eta Aquariid", 45.5, 50, 338, -1), ("Delta Aquariid", 127.0, 25, 340, -16),
           ("Perseid", 140.0, 100, 48, 58), ("Orionid", 208.0, 20, 95, 16),
           ("Leonid", 235.3, 10, 152, 22), ("Geminid", 262.2, 150, 112, 33),
           ("Ursid", 270.7, 10, 217, 76))
MOONS = ("Wolf", "Snow", "Worm", "Pink", "Flower", "Strawberry", "Buck", "Sturgeon", "Harvest",
         "Hunter's", "Beaver", "Cold")


# ---------- Where things are ----------

def day_number(t):
    return (t + 70) / DAY - 10956       # 70 s: the gap between clock and planetary time


def dsin(x):
    return sin(radians(x))


def dcos(x):
    return cos(radians(x))


def wrap(x):
    """An angle between -180 and 180."""
    return (x + 180) % 360 - 180


def orbit(a, e, m):
    """Distance and angle along an oval orbit."""
    m = radians(m % 360)
    big = m + e * sin(m) * (1 + e * cos(m))
    for _ in range(6):
        big -= (big - e * sin(big) - m) / (1 - e * cos(big))
    x, y = a * (cos(big) - e), a * sqrt(1 - e * e) * sin(big)
    return hypot(x, y), degrees(atan2(y, x))


def sun(t):
    """Longitude, latitude and distance."""
    d = day_number(t)
    r, v = orbit(1, 0.016709 - 1.151e-9 * d, 356.0470 + 0.9856002585 * d)
    return (v + 282.9404 + 4.70935e-5 * d) % 360, 0.0, r


def tilted(r, angle, node, tilt):
    """Longitude and latitude of a point on a tilted orbit."""
    x = r * (dcos(node) * dcos(angle) - dsin(node) * dsin(angle) * dcos(tilt))
    y = r * (dsin(node) * dcos(angle) + dcos(node) * dsin(angle) * dcos(tilt))
    z = r * dsin(angle) * dsin(tilt)
    return degrees(atan2(y, x)), degrees(atan2(z, hypot(x, y)))


def moon(t):
    """Longitude, latitude and distance in Earth radii."""
    d = day_number(t)
    node, w = 125.1228 - 0.0529538083 * d, 318.0634 + 0.1643573223 * d
    m, ms = 115.3654 + 13.0649929509 * d, 356.0470 + 0.9856002585 * d
    r, v = orbit(60.2666, 0.0549, m)
    lon, lat = tilted(r, v + w, node, 5.1454)
    e = m + w + node - ms - 282.9404 - 4.70935e-5 * d      # angle from the sun
    f = m + w
    lon += (-1.274 * dsin(m - 2 * e) + 0.658 * dsin(2 * e) - 0.186 * dsin(ms)
            - 0.059 * dsin(2 * m - 2 * e) - 0.057 * dsin(m - 2 * e + ms)
            + 0.053 * dsin(m + 2 * e) + 0.046 * dsin(2 * e - ms) + 0.041 * dsin(m - ms)
            - 0.035 * dsin(e) - 0.031 * dsin(m + ms) - 0.015 * dsin(2 * f - 2 * e)
            + 0.011 * dsin(m - 4 * e))
    lat += (-0.173 * dsin(f - 2 * e) - 0.055 * dsin(m - f - 2 * e) - 0.046 * dsin(m + f - 2 * e)
            + 0.033 * dsin(f + 2 * e) + 0.017 * dsin(2 * m + f))
    r += -0.58 * dcos(m - 2 * e) - 0.46 * dcos(2 * e)
    return lon % 360, lat, r


def around_sun(name, t):
    """Longitude, latitude and distance, as seen from the sun."""
    if name == "Earth":
        lon, _, r = sun(t)
        return (lon + 180) % 360, 0.0, r
    d = day_number(t)
    node, tilt, w, a, e, m = (p if isinstance(p, float) else p[0] + p[1] * d
                              for p in ORBITS[name])
    r, v = orbit(a, e, m)
    lon, lat = tilted(r, v + w, node, tilt)
    if name in ("Jupiter", "Saturn"):       # these two pull on each other
        j, s = 19.8950 + 0.0830853001 * d, 316.9670 + 0.0334442282 * d
        if name == "Jupiter":
            lon += (-0.332 * dsin(2 * j - 5 * s - 67.6) - 0.056 * dsin(2 * j - 2 * s + 21)
                    + 0.042 * dsin(3 * j - 5 * s + 21) - 0.036 * dsin(j - 2 * s)
                    + 0.022 * dcos(j - s) + 0.023 * dsin(2 * j - 3 * s + 52)
                    - 0.016 * dsin(j - 5 * s - 69))
        else:
            lon += (0.812 * dsin(2 * j - 5 * s - 67.6) - 0.229 * dcos(2 * j - 4 * s - 2)
                    + 0.119 * dsin(j - 2 * s - 3) + 0.046 * dsin(2 * j - 6 * s - 69)
                    + 0.014 * dsin(j - 3 * s + 32))
            lat += -0.020 * dcos(2 * j - 4 * s - 2) + 0.018 * dsin(2 * j - 6 * s - 49)
    return lon % 360, lat, r


def planet(name, t):
    """Longitude, latitude and distance, as seen from Earth."""
    lon, lat, r = around_sun(name, t)
    sun_lon, _, sun_r = sun(t)
    x = r * dcos(lat) * dcos(lon) + sun_r * dcos(sun_lon)
    y = r * dcos(lat) * dsin(lon) + sun_r * dsin(sun_lon)
    z = r * dsin(lat)
    return degrees(atan2(y, x)) % 360, degrees(atan2(z, hypot(x, y))), sqrt(x * x + y * y + z * z)


def signal_time(distance):
    """Seconds for a message to cross a distance, at the speed of light."""
    return distance * LIGHT


def flight_time(distance):
    """Seconds to fly there: speed up for half the way, flip, and slow down for the rest."""
    return 2 * sqrt(distance * 1.495979e11 / THRUST)


def body(name, t):
    return sun(t) if name == "Sun" else moon(t) if name == "Moon" else planet(name, t)


def apart(a, b):
    """Degrees between two (longitude, latitude) points."""
    dot = dsin(a[1]) * dsin(b[1]) + dcos(a[1]) * dcos(b[1]) * dcos(a[0] - b[0])
    return degrees(math.acos(max(-1, min(1, dot))))


def equator(lon, lat, r, t):
    """The same point as x, y, z lined up with Earth's equator."""
    tilt = 23.4393 - 3.563e-7 * day_number(t)
    x, y, z = r * dcos(lat) * dcos(lon), r * dcos(lat) * dsin(lon), r * dsin(lat)
    return x, y * dcos(tilt) - z * dsin(tilt), y * dsin(tilt) + z * dcos(tilt)


class Place:
    def __init__(self, latitude, longitude):
        self.lat, self.lon = latitude, longitude

    def local_sky(self, xyz, t):
        """Height above the horizon, and compass direction, in degrees."""
        turn = self.turn(t)
        x, y, z = xyz
        toward = x * dcos(turn) + y * dsin(turn)
        east = -x * dsin(turn) + y * dcos(turn)
        north = z * dcos(self.lat) - toward * dsin(self.lat)
        up = z * dsin(self.lat) + toward * dcos(self.lat)
        return degrees(atan2(up, hypot(east, north))), degrees(atan2(east, north)) % 360

    def turn(self, t):
        return (280.46061837 + 360.98564736629 * (t / DAY - 10957.5) + self.lon) % 360

    def seen(self, name, t):
        """x, y, z from here. The moon is close enough for that to matter."""
        x, y, z = equator(*body(name, t), t)
        if name == "Moon":
            low = self.lat - 0.1924 * dsin(2 * self.lat)
            out, turn = 0.99833 + 0.00167 * dcos(2 * self.lat), self.turn(t)
            x -= out * dcos(low) * dcos(turn)
            y -= out * dcos(low) * dsin(turn)
            z -= out * dsin(low)
        return x, y, z

    def find(self, name, t):
        return self.local_sky(self.seen(name, t), t)

    def height(self, name, t):
        return self.find(name, t)[0]

    def dark(self, t):
        return self.height("Sun", t) < -6

    def crossings(self, name, start, end, level):
        """Return [(time, True if going up)] for each time it passes this height."""
        found, step = [], 600
        t, before = start, self.height(name, start) - level
        while t < end:
            after = self.height(name, t + step) - level
            if (before < 0) != (after < 0):
                low, high = t, t + step
                for _ in range(12):
                    middle = (low + high) / 2
                    if (self.height(name, middle) - level < 0) == (before < 0):
                        low = middle
                    else:
                        high = middle
                found.append((high, before < 0))
            t, before = t + step, after
        return found


# ---------- When things happen ----------

def reaches(angle, target, t, step, limit):
    """The next time a steadily growing angle reaches the target."""
    end, before = t + limit, wrap(angle(t) - target)
    while t < end:
        after = wrap(angle(t + step) - target)
        if before < 0 <= after and after - before < 90:
            low, high = t, t + step
            for _ in range(20):
                middle = (low + high) / 2
                if wrap(angle(middle) - target) < 0:
                    low = middle
                else:
                    high = middle
            return high
        t, before = t + step, after
    return None


def moon_angle(t):
    """0 is a new moon, 90 the first quarter, 180 full, 270 the last quarter."""
    return (moon(t)[0] - sun(t)[0]) % 360


def lit(t):
    return (1 - dcos(moon_angle(t))) / 2


def phase_name(angle):
    for middle, name in ((0, "New moon"), (90, "First quarter"), (180, "Full moon"),
                         (270, "Last quarter")):
        if abs(wrap(angle - middle)) < 6.5:
            return name
    return ("Waxing crescent", "Waxing gibbous", "Waning gibbous", "Waning crescent")[
        int(angle // 90)]


def full_moon_name(t):
    now = time.localtime(t)
    earlier = time.localtime(t - 29.53 * DAY)
    if earlier.tm_mon == now.tm_mon:
        return "Blue Moon"
    if now.tm_mon == 9 and now.tm_mday < 8:
        return "Corn Moon"
    if now.tm_mon == 10 and now.tm_mday < 8:
        return "Harvest Moon"
    return MOONS[now.tm_mon - 1] + " Moon"


def direction(azimuth):
    return COMPASS[round(azimuth / 45) % 8]


def solar_eclipse(place, middle):
    """(time, share of the sun's width covered) at its best from here, or None."""
    best = None
    for n in range(-48, 49):
        t = middle + n * 300
        s, m = place.seen("Sun", t), place.seen("Moon", t)
        if place.local_sky(s, t)[0] < 0:
            continue
        sr, mr = sqrt(sum(v * v for v in s)), sqrt(sum(v * v for v in m))
        gap = degrees(math.acos(min(1, sum(a * b for a, b in zip(s, m)) / sr / mr)))
        covered = (0.2666 / sr + degrees(asin(0.2725 / mr)) - gap) / (2 * 0.2666 / sr)
        if covered > 0.05 and (best is None or covered > best[1]):
            best = t, covered
    return best


def lunar_eclipse(place, middle):
    """(time, share of the moon's width in shadow) at its best from here, or None."""
    best = None
    for n in range(-24, 25):
        t = middle + n * 300
        s, m = sun(t), moon(t)
        shadow = 1.02 * (degrees(asin(1 / m[2])) - 0.2666 / s[2] + 0.0024)
        size = degrees(asin(0.2725 / m[2]))
        deep = (shadow + size - apart(m, (s[0] + 180, 0))) / (2 * size)
        if deep > 0.05 and (best is None or deep > best[1]) and place.height("Moon", t) > 0:
            best = t, deep
    return best


def event(kind, t, title, detail):
    return {"kind": kind, "time": t, "title": title, "detail": detail}


def meteor_events(place, t):
    for name, target, rate, ra, dec in SHOWERS:
        target += 0.01397 * (t / DAY / 365.25 - 30)     # Earth's slow wobble since 2000
        peak = reaches(lambda x: sun(x)[0], target, t - DAY, DAY, 367 * DAY)
        if peak is None:
            continue
        if place is None:
            yield event("meteors", peak, f"{name} meteors", f"Up to {rate} an hour")
            continue
        point = dcos(dec) * dcos(ra), dcos(dec) * dsin(ra), dsin(dec)
        best = None
        for n in range(-24, 25):
            when = peak + n * 1800
            if when > t and place.dark(when):
                high = place.local_sky(point, when)[0]
                if best is None or high > best[1]:
                    best = when, high
        if best and rate * dsin(best[1]) >= 5:
            seen = round(rate * dsin(best[1]) / 5) * 5
            glare = "bright moon" if lit(best[0]) > 0.5 and place.height("Moon", best[0]) > 0 \
                else "no bright moon"
            yield event("meteors", best[0], f"{name} meteors", f"Up to {seen} an hour, {glare}")


def eclipse_events(place, t, years=6):
    end, middle, found = t + years * 365 * DAY, t - DAY, set()
    while middle and middle < end and len(found) < 2:
        new = reaches(moon_angle, 0, middle, DAY / 2, 31 * DAY)
        full = reaches(moon_angle, 180, middle, DAY / 2, 31 * DAY)
        if new and "solar" not in found and abs(moon(new)[1]) < 1.7:
            hit = solar_eclipse(place, new)
            if hit and hit[0] > t:
                found.add("solar")
                share = "Total or very nearly" if hit[1] > 0.97 else \
                    f"About {hit[1] * 100:.0f}% of the way across"
                yield event("solar eclipse", hit[0], "Solar eclipse", share)
        if full and "lunar" not in found and abs(moon(full)[1]) < 1.2:
            hit = lunar_eclipse(place, full)
            if hit and hit[0] > t:
                found.add("lunar")
                yield event("lunar eclipse", hit[0], "Lunar eclipse",
                            "Total, a red moon" if hit[1] > 1 else f"Partial, about {hit[1]:.0%}")
        middle += 29.53 * DAY


def pairing_events(place, t, days=45):
    """Bright planets and the moon passing close together in a dark sky."""
    close, bright = {}, ("Moon", *PLANETS)
    for hour in range(days * 24):
        when = t + hour * HOUR
        if not place.dark(when):
            continue
        spots = {n: body(n, when) for n in bright}
        for i, a in enumerate(bright):
            for b in bright[i + 1:]:
                gap = apart(spots[a], spots[b])
                if (gap < (5 if a == "Moon" else 2) and gap < close.get((a, b), (0, 99))[1]
                        and place.height(a, when) > 5 and place.height(b, when) > 5):
                    close[a, b] = when, gap
    for (a, b), (when, gap) in close.items():
        yield event("pairing", when, f"{a} meets {b}",
                    f"{gap:.0f}° apart, look {direction(place.find(b, when)[1])}"
                    if gap >= 1 else f"Under 1° apart, look {direction(place.find(b, when)[1])}")


def other_events(place, t):
    south = place is not None and place.lat < 0
    names = ("Spring equinox", "Summer solstice", "Fall equinox", "Winter solstice")
    for n in range(4):
        when = reaches(lambda x: sun(x)[0], n * 90, t, DAY, 367 * DAY)
        if when:
            yield event("season", when, names[(n + 2) % 4 if south else n],
                        ("Day and night are about equal", "Longest day of the year",
                         "Day and night are about equal", "Shortest day of the year")[
                             (n + 2) % 4 if south else n])
    for name in ("Mars", "Jupiter", "Saturn"):
        when = reaches(lambda x: sun(x)[0] - planet(name, x)[0], 180, t, DAY, 800 * DAY)
        if when:
            yield event("planet", when, f"{name} at its best", "Bright, and up all night")
    full = reaches(moon_angle, 180, t, DAY / 2, 31 * DAY)
    if full:
        close = moon(full)[2] * 6378 < 361500
        yield event("full moon", full, full_moon_name(full),
                    "Full moon, and a supermoon" if close else "Full moon")
    new = reaches(moon_angle, 0, t, DAY / 2, 31 * DAY)
    if new:
        yield event("new moon", new, "New moon", "Darkest nights for stargazing")


def coming_up(place, t):
    """Everything on the way, soonest first."""
    found = [*meteor_events(place, t), *other_events(place, t)]
    if place:
        found += [*eclipse_events(place, t), *pairing_events(place, t)]
    return sorted(found, key=lambda e: e["time"])


def highlights(events, count=4):
    """The soonest of each kind. The moon's phases are shown elsewhere."""
    kinds, chosen = {"full moon", "new moon"}, []
    for item in events:
        if item["kind"] not in kinds:
            kinds.add(item["kind"])
            chosen.append(item)
    return chosen[:count]


def tonight(place, t):
    """The sun, moon and planets for today."""
    angle = moon_angle(t)
    full = reaches(moon_angle, 180, t, DAY / 2, 31 * DAY)
    system = {name: around_sun(name, t)[0] for name in ("Earth", *ORBITS)}
    far = {name: planet(name, t)[2] for name in ORBITS}
    result = {"system": system, "far": far, "eros": around_sun("Eros", t)[2],
              "moon": moon(t)[0], "angle": angle,
              "phase": phase_name(angle), "lit": lit(t), "full": full,
              "full_name": full_moon_name(full) if full else "", "sunrise": None, "sunset": None,
              "view": None, "later": [], "south": False}
    if place is None:
        return result
    now = time.localtime(t)
    midnight = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 0, 0, 0, 0, 0, -1))
    for when, up in place.crossings("Sun", midnight, midnight + DAY, -0.833):
        result["sunrise" if up else "sunset"] = when
    result["sun_up"] = place.height("Sun", t) > -0.833

    # By day, show the sky as it will be once it's dark.
    view = t
    if not place.dark(t):
        view = next((when for when, up in place.crossings("Sun", t, t + DAY, -6.1) if not up), t)
    dawn = next((when for when, up in place.crossings("Sun", view, view + DAY, -6) if up), None)
    bodies = []
    for name in ("Moon", *PLANETS):
        if name != "Moon" and apart(planet(name, view), sun(view)) < 11:
            continue                            # lost in the sun's glare
        high, azimuth = place.find(name, view)
        if high > 1:
            bodies.append({"name": name, "height": high, "azimuth": azimuth})
        elif dawn:
            rise = next((when for when, up in place.crossings(name, view, dawn, 1) if up), None)
            if rise:
                result["later"].append((name, rise))
    result.update(view=view, live=view == t, bodies=bodies, south=place.lat < 0)
    result["later"].sort(key=lambda item: item[1])
    return result


# ---------- Words ----------

def clock_text(t):
    return time.strftime("%I:%M %p", time.localtime(t + 30)).lstrip("0")


def date_text(t, now):
    when, today = time.localtime(t), time.localtime(now)
    noon = [time.mktime((*day[:3], 12, 0, 0, 0, 0, -1)) for day in (when, today)]
    days = round((noon[0] - noon[1]) / DAY)
    date = time.strftime("%b ", when) + str(when.tm_mday)
    if when.tm_year != today.tm_year and days > 300:
        date += f", {when.tm_year}"
    return f"{date}, " + ("today" if days <= 0 else "tomorrow" if days == 1 else f"in {days} days")


def span_text(seconds):
    """A length of time in its two biggest units."""
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 48 * 60:
        return f"{minutes // 60} hr {minutes % 60} min"
    hours = round(seconds / HOUR)
    return f"{hours // 24} days {hours % 24} hr"


def saved_place():
    try:
        saved = json.loads(SETTINGS.read_text())
        return Place(float(saved["latitude"]), float(saved["longitude"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def report(place, t):
    now = tonight(place, t)
    print(f"Moon: {now['phase'].lower()}, {now['lit']:.0%} lit")
    if now["sunrise"] and now["sunset"]:
        print(f"Sun:  up at {clock_text(now['sunrise'])}, down at {clock_text(now['sunset'])}")
    elif place:
        print("Sun:  " + ("stays up" if now["sun_up"] else "stays down") + " today")
    if now["view"]:
        print("\nIn the sky now:" if now["live"]
              else f"\nIn the sky tonight at {clock_text(now['view'])}:")
        for item in now["bodies"]:
            print(f"  {item['name']:8} look {direction(item['azimuth']):2}, "
                  f"{item['height']:.0f}° up")
        if not now["bodies"]:
            print("  No moon or bright planets")
        for name, when in now["later"]:
            print(f"  {name:8} comes up at {clock_text(when)}")
        print("  (Your fist held at arm's length covers about 10°.)")
    else:
        print("\nTo see planets, set a city first:  tools-widget.py --city \"NAME\"")
    print("\nFrom Earth, by radio and by a ship at a third of Earth's gravity:")
    for name, far in now["far"].items():
        print(f"  {name:8} message {span_text(signal_time(far)):12} "
              f"flight {span_text(flight_time(far))}")
    print("\nComing up:")
    for item in coming_up(place, t):
        print(f"  {date_text(item['time'], t):26} {item['title']}. {item['detail']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--at", nargs=2, type=float, metavar=("LAT", "LON"))
    args = parser.parse_args()
    if args.at and not (abs(args.at[0]) <= 90 and abs(args.at[1]) <= 180):
        sys.exit("Latitude goes from -90 to 90, and longitude from -180 to 180.")
    report(Place(*args.at) if args.at else saved_place(), time.time())
