"""Match report: one line per match in reports/matches.csv (opens directly in Excel)."""
import csv
from datetime import datetime
from pathlib import Path

REPORT_DIR = Path(__file__).parent / "reports"
MIN_MATCH_SEC = 120  # anything shorter is not a real match
MAX_GAP_SEC = 2.0  # longer gaps (pause, alt-tab) are not counted


def clock(seconds):
    return "" if seconds is None else f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


class MatchReport:
    """Measures in real seconds and converts to game time at the end."""

    def __init__(self, game_speed):
        self.speed = game_speed
        self.begun = datetime.now()
        self.start = self.last = None
        self.clicks = {}
        self.tc_idle = {"dark": 0.0, "feudal": 0.0, "castle": 0.0}
        self.housed = 0.0
        self.wood = {"dark": [], "feudal": [], "castle": []}
        self._idle_counted = None

    def update(self, coach, reading, active, now):
        if reading.pop is None or coach.pop.value is None:
            self._idle_counted = None
            return
        if self.start is None:
            self.start = now
        dt = 0.0 if self.last is None or now - self.last > MAX_GAP_SEC else now - self.last
        self.last = now
        age = coach.age.value or "dark"
        if age == "imperial":
            return

        current, maximum = coach.pop.value
        target = {"dark": "feudal", "feudal": "castle"}.get(age)
        if target and coach.age.value and reading.advancing and target not in self.clicks:
            self.clicks[target] = (now - self.start, current)
        if "villager" in active:
            # The first time, the seconds before the alarm are counted too
            self.tc_idle[age] += now - (self._idle_counted or coach.tc_idle_since)
            self._idle_counted = now
        else:
            self._idle_counted = None
        if maximum < coach.settings["pop_cap"] and current >= maximum:
            self.housed += dt
        if reading.wood is not None:
            self.wood[age].append(reading.wood)

    def row(self, profile):
        game = lambda s: round(s * self.speed)  # noqa: E731
        mean = lambda xs: round(sum(xs) / len(xs)) if xs else ""  # noqa: E731
        feudal, feudal_pop = self.clicks.get("feudal", (None, ""))
        castle, castle_pop = self.clicks.get("castle", (None, ""))
        return {
            "date": f"{self.begun:%Y-%m-%d %H:%M}",
            "profile": profile,
            "length": clock(game(self.last - self.start)),
            "feudal_click": clock(None if feudal is None else game(feudal)),
            "feudal_pop": feudal_pop,
            "castle_click": clock(None if castle is None else game(castle)),
            "castle_pop": castle_pop,
            "tc_idle_dark_sec": game(self.tc_idle["dark"]),
            "tc_idle_feudal_sec": game(self.tc_idle["feudal"]),
            "tc_idle_castle_sec": game(self.tc_idle["castle"]),
            "housed_sec": game(self.housed),
            "avg_wood_dark": mean(self.wood["dark"]),
            "avg_wood_feudal": mean(self.wood["feudal"]),
            "avg_wood_castle": mean(self.wood["castle"]),
        }

    def save(self, profile, folder=REPORT_DIR):
        if self.start is None or self.last - self.start < MIN_MATCH_SEC:
            return None
        row = self.row(profile)
        folder.mkdir(exist_ok=True)
        path = folder / "matches.csv"
        try:
            self._append(path, row)
        except PermissionError:  # the file is open in Excel
            path = folder / f"match_{self.begun:%Y-%m-%d_%H-%M-%S}.csv"
            self._append(path, row)
        print(f"\nMatch report ({path}):")
        for key, value in row.items():
            print(f"  {key:<20} {value}")
        return path

    @staticmethod
    def _append(path, row):
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
            writer = csv.DictWriter(f, row, delimiter=";")
            if new:
                writer.writeheader()
            writer.writerow(row)
