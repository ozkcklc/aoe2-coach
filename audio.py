"""Sound queue: one sound at a time, most important first, with a cooldown per alarm."""
import itertools
import queue
import threading
import time
import winsound
from pathlib import Path

SOUND_DIR = Path(__file__).parent / "sounds"
PRIORITY = {"house": 1, "two_houses": 1, "villager": 2, "click_up": 3, "click_castle": 3, "click_imperial": 3,
            "idle": 4, "farm": 5, "pasture": 5, "imperial_buildings": 3, "feudal_buildings": 3, "castle_buildings": 3, "vills_stone": 6, "stone_done": 6, "army": 5, "attack": 3, "harass": 4, "protect": 0, "gold_to_wood": 5, "spend_food": 6, "spend_wood": 6, "spend_gold": 6, "trade": 6, "sell_food": 6, "sell_wood": 6, "buy_food": 6,
            "vills_food": 6, "vills_wood": 6, "vills_gold": 6}
PRIORITY |= {f"counter_{u}": 1 for u in (
    "skirmishers", "archers", "knights", "scouts", "pikemen", "camels", "swordsmen", "eagles", "mangonels",
    "scorpions", "monks", "light_cavalry", "champi")}
SAME_COOLDOWN = {"two_houses": "house"}  # two versions of the same message
PLAN = 0  # the plan comes before anything that is waiting
PLAN_GAP_SEC = 0.6  # pause between the parts of the plan
MAX_WAIT_SEC = 3.0  # an alarm that has waited longer than this is out of date


def sound_file(name, language="da"):
    """The sound in the chosen language. Names such as Ballistics only exist in English (and Danish)."""
    path = SOUND_DIR / language / f"{name}.wav"
    return path if path.exists() else SOUND_DIR / "en" / f"{name}.wav"


def play_wav(name, language="da"):
    winsound.PlaySound(str(sound_file(name, language)),
                       winsound.SND_FILENAME | winsound.SND_NODEFAULT)


class AudioManager:
    def __init__(self, cooldowns, play=play_wav, clock=time.monotonic):
        self.cooldowns = cooldowns
        self.play = play
        self.language = "da"
        self.clock = clock
        self.last = {}
        self.items = queue.PriorityQueue()
        self.counter = itertools.count()
        self.lock = threading.Lock()
        self.plans = 0  # plans queued or playing
        self.stopped = -1
        self.plan_gap = PLAN_GAP_SEC
        threading.Thread(target=self._worker, daemon=True).start()

    def alarm(self, name):
        """Queue the alarm. False if it is still on cooldown."""
        if self.plans:
            return False  # the plan must not be interrupted; the alarm returns afterwards if it still applies
        now = self.clock()
        timer = SAME_COOLDOWN.get(name, name)
        if timer in self.last and now - self.last[timer] < self.cooldowns[timer]:
            return False
        self.last[timer] = now
        self.items.put((PRIORITY[name], next(self.counter), name, now + MAX_WAIT_SEC))
        return True

    def say(self, name):
        """Hotkey feedback: always first in the queue, no cooldown."""
        self.items.put((0, next(self.counter), name, None))

    def remind(self, name):
        """One-off reminder: may wait its turn but is never dropped."""
        self.items.put((2, next(self.counter), name, None))

    def plan(self, names):
        """A longer message in several parts. Nothing may interrupt it: alarms wait until it is done."""
        if names:
            with self.lock:
                self.plans += 1
            self.items.put((PLAN, next(self.counter), tuple(names), None))

    def toggle_plan(self, names):
        """Hotkey: read the plan aloud, or stop it if it is playing."""
        if self.plans:
            self.stop_plan()
        else:
            self.plan(names)

    def stop_plan(self):
        """Stop after the part that is being spoken right now."""
        self.stopped = next(self.counter)  # plans queued before this number are stopped

    def _play_plan(self, names, number):
        try:
            for name in names:
                if self.stopped > number:
                    return
                self._play_one(f"slow_{name}" if sound_file(f"slow_{name}", self.language).exists() else name)
                time.sleep(self.plan_gap)
        finally:
            with self.lock:
                self.plans -= 1

    def _play_one(self, name):
        try:
            self.play(name, self.language)
        except RuntimeError as e:
            print(f"Cannot play {name}.wav ({e}). Run generate_sounds.py")

    def finish(self, name, wait_sec=8.0):
        """Drop the rest of the queue, say one last thing and wait until it has been said."""
        self.stop_plan()
        while not self.items.empty():
            try:
                self.items.get_nowait()
                self.items.task_done()
            except queue.Empty:
                break
        self.say(name)
        end = time.monotonic() + wait_sec
        while self.items.unfinished_tasks and time.monotonic() < end:
            time.sleep(0.05)

    def _worker(self):
        while True:
            _, number, name, expires = self.items.get()
            try:
                if isinstance(name, tuple):
                    self._play_plan(name, number)
                elif expires is None or self.clock() <= expires:
                    self._play_one(name)
            finally:
                self.items.task_done()
