"""Alarm rules. Pure logic without screen or sound, so it can be tested on its own."""
from dataclasses import dataclass
from difflib import SequenceMatcher

AGES = ("dark", "feudal", "castle", "imperial")
LOST_GAME_SEC = 60.0  # pop unreadable for this long = the match is over (a short alt-tab does not count)
STALE_POP_SEC = 2.0  # pop unreadable for this long = menu, no alarms
CLICK_HOLD_SEC = 15.0  # covers the gap from the red bar disappearing until the new age is confirmed


BLACKSMITH_TECHS = {"fletching", "padded_archer", "forging", "scale_barding", "scale_mail"}
SMITHY = BLACKSMITH_TECHS | {"iron_casting", "blast_furnace", "chain_barding", "plate_barding", "bodkin_arrow",
                             "bracer", "leather_archer", "ring_archer", "chain_mail", "plate_mail"}
MAX_SPLIT = 60  # the largest number of villagers on one resource that has a sound
TC_WOOD = 275  # civs can have their own prices in config.json
FARM_WOOD = 60
HOUSE_WOOD = 25
HOUSE_ROOM = 5  # civs can have their own in config.json
TC_ROOM = 5  # population room from one TC


@dataclass
class Reading:
    """Raw reading from one tick. None = could not be read / not checked."""
    pop: tuple[int, int] | None = None
    wood: int | None = None
    food_vills: int | None = None
    idle_vills: int | None = None
    tc_item: str | None = None  # name of the TC icon found in the queue
    age: str | None = None
    advancing: bool = False  # red bar: advancing to the next age
    # Read in turn, one per tick, otherwise None
    food: int | None = None
    gold: int | None = None
    wood_vills: int | None = None
    gold_vills: int | None = None
    stone_vills: int | None = None
    villagers: int | None = None  # all villagers, including idle ones and builders
    tc_working: int | None = None  # number of TC icons in progress (without age-ups)
    other_working: int | None = None  # number of other icons in progress, mostly military
    techs: tuple = ()  # names of upgrades in the queue
    stone: int | None = None  # read in turn like food
    units: tuple = ()  # the type of each military unit in the queue, e.g. ("knights", "knights")


def add_civs(config, extra):
    """Put the game's tech trees (civs.json) underneath our own settings in config.json."""
    for name, data in extra.items():
        config["civs"][name] = {**data, **config["civs"].get(name, {})}
    return config


def add_maps(config, extra):
    """Add the game's maps (maps.json) after our own in config.json, which take precedence."""
    for name, data in extra.items():
        config["maps"].setdefault(name, data)
    return config


def civ_names(config):
    """{name on screen: key}. The game writes e.g. "Maya" where the files say "mayans"."""
    return {data.get("label", key).lower(): key for key, data in config["civs"].items()}


def alike(a, b):
    return SequenceMatcher(None, a, b).ratio()


def same_owner(a, b):
    """Same (player, civ), even if one letter was misread."""
    return alike(a[1], b[1]) >= 0.75 and (a[0] == b[0] or alike(a[0], b[0]) >= 0.5)


class Confirmed:
    """Only changes value once the same new value has been read several times in a row."""

    def __init__(self, repeats=2):
        self.repeats = repeats
        self.value = None
        self._candidate = None
        self._count = 0

    def update(self, new):
        if new is None:
            return self.value
        self._count = self._count + 1 if new == self._candidate else 1
        self._candidate = new
        if self._count >= (2 if self.value is None else self.repeats):
            self.value = new
        return self.value


class Coach:
    def __init__(self, config, profile_key, tc_alarm=True):
        self.settings = config["settings"]
        self.profiles = config["profiles"]
        self.profile_key = profile_key
        self.maps = config["maps"]
        self.map_key = None  # chosen in the start window
        self.strategies = config["strategies"]
        self.strategy_key = "medium"
        self.chosen_civ = None
        self.civs = config["civs"]
        self.styles = config["styles"]
        self.upgrades = config["upgrades"]
        self.upgrade_order = config["upgrade_order"]
        self.war_order = config["war_order"]
        self.reminders = config.get("reminders", [])
        self.tc_alarm = tc_alarm
        self.match_id = 0
        self.farm_enabled = True
        self.reset()

    def reset(self):
        """New match: forget everything."""
        self.match_id += 1
        self.civ = self.chosen_civ or self.settings["civ"]
        self.civ_known = self.chosen_civ is not None
        self._civ_guess = Confirmed()
        self.pop = Confirmed()
        self.food_vills = Confirmed()
        self.wood_vills = Confirmed()
        self.gold_vills = Confirmed()
        self.stone_vills = Confirmed()
        self.villagers = Confirmed()
        self.food = self.gold = self.stone = None
        self._stone_drop = None
        self.castle_built = False
        self.army_since = None  # when the profile wants an army
        # The text shows the new age right after the click, shortly before the red bar is visible.
        # A change therefore has to hold for about 4 seconds.
        self.age = Confirmed(repeats=8)
        self.last_pop_seen = None
        self.feudal_click = None  # last seen on the way to Feudal
        self.last_advancing = None
        self.tc_seen = False  # have we seen a TC working in this match?
        self.tcs = 1  # number of TCs we have seen working at the same time
        self._more_tcs = None  # (count, since when)
        self._producing = []  # (time, number of buildings making something)
        self.room = Confirmed(repeats=3)  # the highest population the buildings allow
        self.castle_click = False
        self.tcs_placed = 0
        self._wood = None
        self._wood_drop = None
        self.age_reached = {}
        self.reminded = set()
        self.loom_seen = False
        self.castle_calls = (0, None)  # (times "Enough stone for a Castle" was said about this pile, last time)
        self.boar_called = None  # when "Lure the boar" was said
        self.upgrades_done = set()
        self.upgrade_calls = {}  # name -> (times said, last time)
        self.last_upgrade_call = None
        self.blacksmith_called = None  # when "Build a blacksmith" was said
        self.production = 0  # most military buildings seen working at the same time
        self._more_production = None  # (count, since when)
        self.military_placed = 0  # seen as wood dropping by the price of a military building
        self._building_drop = None
        self.age_up = None  # the current age-up: {"to", "seconds", "seen", "gone", "said"}
        self.placed = {"camp": 0, "barracks": 0, "smithy": 0, "feudal": 0}  # buildings seen as drops in wood
        self._placed_drop = None
        self.building_called = None  # when "Build a range" (or stable/barracks) was last said
        self.building_calls = {}  # (age, number of buildings) -> times said
        self.unit_seconds = {}  # type -> seconds in the queue, with recent time counting most
        self._units_seen_at = None
        self.owners = []  # [owner, times seen]; the one seen most is the player
        self.reset_timers()

    def reset_timers(self):
        self.tc_idle_since = None
        self.idle_vill_since = None
        self.farm_ticks = 0
        self.no_army_since = None
        self.short_of = None  # (resource, since when)
        self.can_click_since = None
        self.gold_heavy_since = None  # gold is piling up while wood is missing
        self.stone_advice = None  # (alarm, since when)
        self.villager_peaks = []  # (time, villagers) for the recent past
        self.full_pop_since = None
        self.low_gold_since = None
        self.piling_up = {}  # resource -> since when

    @property
    def strategy(self):
        return self.strategies[self.strategy_key]

    @property
    def profile(self):
        """The map's profile, adjusted to the chosen strategy."""
        base, strategy = self.profiles[self.profile_key], self.strategy
        closed = any(m.get("closed") and m.get("profile") == self.profile_key for m in self.maps.values())
        army = dict(base["army"])
        army["from"] = "castle" if closed else strategy.get("army_from", army["from"])
        if army["from"] == "feudal" and not army["feudal"]:
            army["feudal"] = 8  # the map itself does not call for an army in Feudal
        for age in ("feudal", "castle"):
            army[age] = round(army[age] * strategy["army_size"])
        army["imperial"] = self.settings["pop_cap"]  # keep going until pop is full
        reminders = list(base.get("reminders", []))
        reminders += [r for r in strategy.get("reminders", []) if not (closed and r.get("open_only"))]
        return {**base, "army": army, "reminders": reminders,
                "feudal_target_pop": base["feudal_target_pop"] + strategy["feudal_pop"]}

    def configure(self, map, civ, strategy, speed=None):
        """The choice from the start window. civ "auto" means it is read from the screen."""
        if speed is not None:
            self.settings["game_speed"] = float(speed)  # the report reads it from here too
        self.map_key = map
        self.strategy_key = strategy
        self.chosen_civ = None if civ == "auto" else civ
        self.reset()
        # Arabia has one profile per style, the other maps have one
        self.profile_key = self.maps[map].get("profile") or self.styles[self.style]["profile"]

    @property
    def costs(self):
        return self.civs[self.civ].get("costs", self.civs["standard"]["costs"])

    @property
    def style(self):
        """archers, cavalry or infantry: decided by the civ, otherwise by the profile."""
        return self.civs[self.civ].get("style") or self.profile.get("style", "cavalry")

    def see_civ(self, name):
        """Lock the civ once it has been read the same way twice. Return True when that just happened."""
        if self.civ_known or name is None or self._civ_guess.update(name) is None:
            return False
        self.civ = self._civ_guess.value
        self.civ_known = True
        arabia = [s["profile"] for s in self.styles.values()]
        if self.profile_key in arabia:  # e.g. Mayans cannot make scouts
            self.profile_key = self.styles[self.style]["profile"]
        return True

    def next_profile(self):
        keys = list(self.profiles)
        self.profile_key = keys[(keys.index(self.profile_key) + 1) % len(keys)]
        return self.profile_key

    def update(self, r: Reading, now: float) -> list[str]:
        """Return the alarms whose condition is met right now (ignoring cooldowns)."""
        if r.pop is None:
            unseen = None if self.last_pop_seen is None else now - self.last_pop_seen
            if unseen is None or unseen > STALE_POP_SEC:
                self.reset_timers()
                if unseen is not None and unseen > LOST_GAME_SEC:
                    self.reset()
                return []
        else:
            self.last_pop_seen = now

        pop = self.pop.update(r.pop)
        food_vills = self.food_vills.update(r.food_vills)
        self.wood_vills.update(r.wood_vills)
        self.gold_vills.update(r.gold_vills)
        self.stone_vills.update(r.stone_vills)
        self.villagers.update(r.villagers)
        self.food = self.food if r.food is None else r.food
        self.gold = self.gold if r.gold is None else r.gold
        self._read_stone(r.stone)
        previous = self.age.value
        age = self.age.update(r.age) or "dark"
        if previous and age != previous:
            if age == "dark":  # you cannot go back: this is a new match
                self.reset()
                self.age.value = "dark"
                return []
            self.age_reached[age] = now
            if self.age_up and self.age_up["to"] == age:
                self.age_up["seconds"] = float("inf")  # reached: say the plan now if it has not been said
            # Whatever was forgotten in the last age may be mentioned once more
            least = self.settings["upgrades"]["max_calls"] - 1
            self.upgrade_calls = {n: (min(calls, least), None) for n, (calls, _) in self.upgrade_calls.items()}
        elif previous is None and self.age.value not in (None, "dark"):
            # Started in the middle of a match: assume the upgrades of earlier ages are done
            self.castle_built = age == "imperial"
            self.upgrades_done |= {n for n, u in self.upgrades.items() if AGES.index(u["age"]) < AGES.index(age)}
        for name in r.techs:
            while name:  # if Iron Casting is seen, Forging is done too
                self.upgrades_done.add(name)
                name = self.upgrades.get(name, {}).get("after")
        if pop is None:
            self.reset_timers()
            return []

        if r.advancing or r.tc_item not in (None, "unknown") or age != "dark":
            self.tc_seen = True
        self.loom_seen = self.loom_seen or r.tc_item == "loom"
        no_tc_yet = (self.profile.get("starts_without_tc") or self.maps.get(self.map_key, {}).get("starts_without_tc")
                     ) and not self.tc_seen

        current, maximum = pop
        cap = self.settings["pop_cap"]
        alarms = []

        needs_houses = not no_tc_yet and not self.civs[self.civ].get("no_houses")
        if needs_houses and maximum < cap:
            margin, room = self._house_margin(age, r, now), self.civs[self.civ].get("house_room", HOUSE_ROOM)
            if maximum - current <= margin:
                one_is_enough = maximum + room >= cap or maximum + room - current > margin
                alarms.append("house" if one_is_enough or (r.wood or 0) < 2 * HOUSE_WOOD else "two_houses")

        # In Dark Age an unknown icon is almost always the TC. Later it is typically military.
        tc_busy = r.advancing or r.tc_item not in (None, "unknown") or (
            r.tc_item == "unknown" and age == "dark")
        working = max(int(tc_busy), (r.tc_working or 0) + int(r.advancing))
        if not r.advancing:  # a villager queued behind the age-up can look like one more TC
            self._learn_tcs(working, now)
        self._notice_lost_tc(r.pop, working)
        self._learn_production(r.other_working or 0, now)
        self._learn_units(r.units, now)
        self._count_needed(r.wood, age)
        self._count_military(r.wood, age)  # before _count_tcs, which stores the new wood
        if self.tc_alarm and not no_tc_yet and working < self.tcs and current < cap and not self._enough_villagers():
            if self.tc_idle_since is None:
                self.tc_idle_since = now
            if now - self.tc_idle_since > self.settings["tc_idle_debounce_sec"]:
                alarms.append("villager")
        else:
            self.tc_idle_since = None

        if r.advancing and age == "dark":
            self.feudal_click = now
            self.age_reached.setdefault("to_feudal", now)
        if r.advancing and age == "feudal":
            self.castle_click = True
        self._count_tcs(r.wood, age)
        self._follow_age_up(r.advancing, now)
        if r.advancing:
            self.last_advancing = now
        clicked = (self.last_advancing is not None
                   and now - self.last_advancing < CLICK_HOLD_SEC)
        if not clicked and self._can_click(age, current):
            alarms.append({"dark": "click_up", "feudal": "click_castle", "castle": "click_imperial"}[age])
            if self.can_click_since is None:
                self.can_click_since = now
            # Can afford Imperial but no click: the two buildings are probably missing
            if (age == "castle" and not self.castle_built and not self.civs[self.civ].get("free_ages")
                    and now - self.can_click_since >= self.settings["imperial_buildings"]["stuck_sec"]):
                alarms[-1] = "imperial_buildings"
            elif (self._missing_buildings(age)
                    and now - self.can_click_since >= self.settings["age_buildings"]["stuck_sec"]):
                alarms[-1] = {"dark": "feudal_buildings", "feudal": "castle_buildings"}[age]
        else:
            self.can_click_since = None

        if r.idle_vills:
            if self.idle_vill_since is None:
                self.idle_vill_since = now
            if now - self.idle_vill_since > self.settings["idle_vill_debounce_sec"]:
                alarms.append("idle")
        else:
            self.idle_vill_since = None

        if self._needs_farm(r.wood, food_vills, age):
            self.farm_ticks += 1
            if self.farm_ticks >= 2:
                alarms.append("pasture" if self.civs[self.civ].get("pastures") else "farm")
        else:
            self.farm_ticks = 0

        if self._needs_army(r, age, current, now):
            if self.no_army_since is None:
                self.no_army_since = now
            if now - self.no_army_since >= self.settings["army"]["debounce_sec"]:
                alarms.append("army")
        else:
            self.no_army_since = None

        if self._losing_villagers(now):
            alarms.append("protect")
        if self._should_harass(age, current):
            alarms.append("harass")

        rules = self.settings["military"]
        if age in ("castle", "imperial") and current >= rules["attack_pop"]:
            if self.full_pop_since is None:
                self.full_pop_since = now
            if now - self.full_pop_since >= rules["attack_hold_sec"]:
                alarms.append("attack")
        else:
            self.full_pop_since = None

        short = self._short_resource(age, current, r.advancing)
        if short is None:
            self.short_of = None
        elif self.short_of is None or self.short_of[0] != short:
            self.short_of = (short, now)
        elif now - self.short_of[1] >= self.settings["balance"]["debounce_sec"] and not {"farm", "pasture"} & set(alarms):
            alarms.append(f"vills_{short}")
        advice = self._castle_advice(age)
        if advice is None:
            self.stone_advice = None
        elif self.stone_advice is None or self.stone_advice[0] != advice:
            self.stone_advice = (advice, now)
        elif now - self.stone_advice[1] >= self.settings["castle"]["debounce_sec"]:
            alarms.append(advice)

        if self._needs_trade(r.wood, age):
            if self.low_gold_since is None:
                self.low_gold_since = now
            if now - self.low_gold_since >= self.settings["trade"]["debounce_sec"]:
                alarms.append("trade")
        else:
            self.low_gold_since = None
        piles = self._piles(r.wood, age, now)
        if self._gold_heavy(age, now):  # the gold cannot be used without wood
            alarms = [a for a in alarms if a not in ("vills_food", "vills_wood", "vills_gold")] + ["gold_to_wood"]
            piles = [a for a in piles if a != "spend_gold"]
        if "attack" in alarms:  # full pop: there is no room to spend more on army
            piles = [a for a in piles if not a.startswith("spend_")]
        return alarms + piles

    def _learn_tcs(self, working, now):
        """Raise the number of known TCs when several have worked at once for 3 seconds."""
        if working <= self.tcs:
            self._more_tcs = None
        elif self._more_tcs is None or self._more_tcs[0] != working:
            self._more_tcs = (working, now)
        elif now - self._more_tcs[1] >= 3:
            self.tcs = working

    def _house_margin(self, age, r, now):
        """Free room at which a house is needed: more when several buildings make units, docks included.

        Uses the last 30 seconds, because the number drops for a moment between two units.
        """
        rules = self.settings["house_production"]
        self._producing = [(t, n) for t, n in self._producing if now - t <= 30]
        self._producing.append((now, (r.tc_working or 0) + (r.other_working or 0)))
        counts = sorted(n for _, n in self._producing)
        usual = counts[int(len(counts) * 0.8)]
        return max(self.settings["house_margin"][age], min(rules["max"], usual * rules["per_building"]))

    def _notice_lost_tc(self, pop, working):
        """A lost TC takes its population room with it. A lost house does too, but then all TCs still work.

        If this is wrong, _learn_tcs corrects it as soon as they all work again.
        """
        before = self.room.value
        room = self.room.update(pop and pop[1])
        if before and before - room >= TC_ROOM and working < self.tcs and self.tcs > 1:
            self.tcs_placed = self.extra_tcs_built  # do not start saving wood for it again
            self.tcs -= 1

    def see_owner(self, owner):
        """Count the owner of the selection. Players mostly select their own things."""
        if owner is None:
            return
        for entry in self.owners:
            if same_owner(entry[0], owner):
                entry[1] += 1
                return
        self.owners.append([owner, 1])

    def needs_owner(self):
        return max((n for _, n in self.owners), default=0) < 5

    def is_enemy(self, owner):
        if owner is None or self.needs_owner():
            return False
        return not same_owner(max(self.owners, key=lambda e: e[1])[0], owner)

    def counter(self, weak_to):
        """The best unit against an enemy that the player's civ can make in this age."""
        civ, age = self.civs[self.civ], self.age.value or "dark"
        # Each unit unlocks in a certain age, and some do not exist for the civ at all (from the game's tech tree)
        opens = civ.get("unit_ages", self.civs["standard"]["unit_ages"])

        def ready(unit):
            return unit in opens and AGES.index(opens[unit]) <= AGES.index(age)

        fast = next((u for u in (civ.get("fast_unit", "knights"), "scouts") if ready(u)), None)
        options = []
        for unit in weak_to:
            if unit in ("knights", "light_cavalry") and not ready(unit):
                unit = fast
            if unit == "swordsmen" and not ready(unit):
                unit = "champi"  # infantry of the South American civs
            if unit and ready(unit):
                options.append(unit)
        # The last ones are expensive or slow, so only when there is nothing else
        first = [u for u in options if u not in ("swordsmen", "monks", "mangonels")]
        return next(iter(first or options), None)

    def expected_counter(self, now):
        """[sound] once per age, when the army is big enough that the enemy will probably respond to it."""
        age, rules, key = self.age.value, self.settings["expect_counter"], f"mix_{self.age.value}"
        reached = self.age_reached.get(age)
        if (age not in ("castle", "imperial") or key in self.reminded or reached is None
                or now - reached < rules["after_sec"] or self.pop.value is None or self.villagers.value is None
                or self.pop.value[0] - self.villager_count < rules["army"]):
            return []
        main = self.army_types()[:1] or [self.styles[self.style]["type"]]
        if main[0] in ("infantry", "spearmen", "eagles"):
            return []  # the response cannot be guessed here
        self.reminded.add(key)
        mix = "knights" if main[0] in ("archers", "skirmishers", "cav_archers") else "skirmishers"
        return [f"mix_{self.civs[self.civ].get('fast_unit', mix) if mix == 'knights' else mix}"]

    def _losing_villagers(self, now):
        """Several villagers died within a short time. A very large drop is a misreading."""
        rules, count = self.settings["protect"], self.villagers.value
        if count is None:
            return False
        self.villager_peaks = [(t, n) for t, n in self.villager_peaks if now - t <= rules["within_sec"]]
        self.villager_peaks.append((now, count))
        lost = max(n for _, n in self.villager_peaks) - count
        return rules["lost"] <= lost <= rules["misread"]

    def _should_harass(self, age, current):
        """Aggressive: the army is big enough to harass enemy villagers."""
        size = self.strategy.get("harass", {}).get(age)
        return (size is not None and self.villagers.value is not None
                and AGES.index(age) >= AGES.index(self.profile["army"]["from"])
                and current < self.settings["military"]["attack_pop"]
                and current - self.villager_count >= size)

    def _learn_units(self, units, now):
        """What is the player making? Time in the queue roughly matches the number of units."""
        passed = 0 if self._units_seen_at is None else min(now - self._units_seen_at, 2.0)
        self._units_seen_at = now
        fade = 0.5 ** (passed / self.settings["army_types"]["half_life_sec"])
        for kind in {*self.unit_seconds, *units}:
            self.unit_seconds[kind] = self.unit_seconds.get(kind, 0) * fade + passed * units.count(kind)

    def army_types(self):
        """The most common types, most important first. Empty if none have been seen."""
        rules, total = self.settings["army_types"], sum(self.unit_seconds.values())
        if total < rules["min_sec"]:
            return []
        kinds = [k for k, s in self.unit_seconds.items() if s >= rules["min_share"] * total]
        return sorted(kinds, key=self.unit_seconds.get, reverse=True)[:rules["most"]]

    def _war_orders(self):
        """The order for each type in the army, or for the civ's style while the type is still unknown."""
        age, kinds = self.age.value, self.army_types()
        if kinds:
            return [self.war_order[k].get(age, []) for k in kinds]
        usual = self.war_order[self.styles[self.style]["type"]].get(age, [])
        return [[n for n in usual if not self.upgrades[n].get("unit")]]

    def _learn_production(self, working, now):
        """Like _learn_tcs: every working military building has its own icon in the queue."""
        if working <= self.production:
            self._more_production = None
        elif self._more_production is None or self._more_production[0] != working:
            self._more_production = (working, now)
        elif now - self._more_production[1] >= 3:
            self.production = working

    def _count_military(self, wood, age):
        """Barracks, range and stable cost the same: a drop by that price which also holds in the next reading."""
        if wood is None or age == "dark":
            return
        if self._building_drop is not None:
            if abs(wood - self._building_drop) <= 60:
                self.military_placed += 1
            self._building_drop = None
        elif self._wood is not None and -20 <= self._wood - wood - self.settings["military"]["building_wood"] <= 2:
            self._building_drop = wood

    def _count_needed(self, wood, age):
        """Buildings required for the next age: a drop by the price which also holds in the next reading."""
        prices = self.settings["age_buildings"]["prices"].get(age)
        if wood is None or prices is None:
            return
        if self._placed_drop is not None:
            kind, after = self._placed_drop
            if abs(wood - after) <= 60:
                self.placed[kind] += 1
            self._placed_drop = None
        elif self._wood is not None:
            drop = self._wood - wood
            kind = next((k for k, price in prices.items() if -20 <= drop - price <= 2), None)
            if kind:
                self._placed_drop = (kind, wood)

    def _missing_buildings(self, age):
        """How many of the two required buildings are missing, as far as we can see? 0 for civs without the requirement."""
        if self.civs[self.civ].get("free_ages") or age not in ("dark", "feudal"):
            return 0
        if age == "dark":  # Mill, Lumber Camp, Mining Camp and Barracks. A Dock cannot be told apart
            return max(0, 2 - self.placed["camp"] - self.placed["barracks"])
        # Range, Stable and Market cost the same as Barracks, which do not count towards Castle
        bought = self.placed["feudal"] - (0 if self.placed["barracks"] else 1)
        seen = sum(any(self.unit_seconds.get(u) for u in units) for units in (
            ("archers", "skirmishers", "cav_archers"), ("scouts", "knights", "camels")))
        smithy = bool(self.placed["smithy"] or self.upgrades_done & BLACKSMITH_TECHS)
        return max(0, 2 - max(bought, seen) - smithy)

    def _needed_advice(self, now):
        """One reminder in good time, before the food for the next age is ready."""
        age, rules = self.age.value, self.settings["age_buildings"]
        sound = {"dark": "feudal_buildings", "feudal": "castle_buildings"}.get(age)
        if (sound is None or sound in self.reminded or self.pop.value is None
                or self.age_up and self.age_up["seconds"] != float("inf")  # already advancing
                or not self._missing_buildings(age)):
            return []
        if age == "dark":
            ready = self.pop.value[0] >= rules["dark_pop"]
        else:
            ready = ((self.food or 0) >= rules["food_share"] * self.costs["castle"]["food"]
                     and now - self.age_reached.get("feudal", float("-inf")) >= rules["after_plan_sec"])
        if not ready:
            return []
        self.reminded.add(sound)
        return [sound]

    @property
    def military_buildings(self):
        """The player has at least this many military buildings, as far as we can see."""
        return max(self.production, self.military_placed)

    @property
    def villager_count(self):
        """All villagers according to the game, or those working if the total was read too low."""
        counts = (self.food_vills, self.wood_vills, self.gold_vills, self.stone_vills)
        return max(self.villagers.value or 0, sum(c.value or 0 for c in counts))

    def _enough_villagers(self):
        # A little slack, so it does not nag about the last few
        return self.villager_count >= self.settings["max_villagers"] - self.settings["villager_slack"]

    def _needs_army(self, r, age, current, now):
        """The army is below the profile's target, nothing is in production, and a unit is affordable."""
        plan = self.profile["army"]
        if AGES.index(age) < AGES.index(plan["from"]):
            return False
        if self.army_since is None:
            self.army_since = self.age_reached.get(plan["from"], now)
        if current >= min(self.pop.value[1], self.settings["pop_cap"]):
            return False  # no room: then houses are what is missing
        if (now - self.army_since < self.settings["army"]["grace_sec"] or self.villagers.value is None
                or r.other_working is None or r.other_working > 0 or self._can_click(age, current)):
            return False
        cost = self.styles[self.style][age]
        stock = {"food": self.food, "wood": r.wood, "gold": self.gold}
        return (current - self.villager_count < plan[age]
                and all((stock[k] or 0) >= cost[k] for k in cost))

    def _army_reminders(self):
        """Build barracks on the way to Feudal, then the civ's military building."""
        start = self.profile["army"]["from"]
        barracks = {"age": "to_feudal" if start == "feudal" else "feudal", "after_sec": 5, "sound": "build_barracks"}
        after = 12 if start == "feudal" else 35  # in Castle, Bow Saw and extra TCs come first
        return [barracks, {"age": start, "after_sec": after, "sound": self.styles[self.style]["building"]}]

    def _castle_stone(self):
        """The price of a Castle. Some civs get a discount."""
        return self.civs[self.civ].get("castle_stone", {}).get(self.age.value, self.settings["castle"]["stone"])

    def _read_stone(self, stone):
        """A Castle is seen as a drop of about 650 stone which also holds in the next reading."""
        if stone is None:
            return
        if self._stone_drop is not None:
            if abs(stone - self._stone_drop) <= 60:
                self.castle_built = True
            self._stone_drop = None
        elif self.stone is not None and -50 <= self.stone - stone - self._castle_stone() <= 5:
            self._stone_drop = stone
        self.stone = stone

    def _castle_advice(self, age):
        """Villagers on stone once the extra TCs are placed, and a Castle once there is enough stone."""
        rules, working = self.settings["castle"], self.stone_vills.value
        if self.stone is None or working is None or age not in ("castle", "imperial"):
            return None
        if self.castle_built:
            return "stone_done" if working >= 3 else None
        starts = (self.strategy.get("castle_from", "castle"), self.civs[self.civ].get("castle_from", "castle"))
        if AGES.index(age) < max(AGES.index(a) for a in starts) or self._saving_for_tcs(age):
            return None
        if self.stone >= self._castle_stone():
            return None  # "Enough stone for a Castle" is said by _castle_ready
        few = working < rules["villagers"] - 1  # one more or less is fine
        return "vills_stone" if few and self.villager_count >= rules["min_villagers"] else None

    def _needs_trade(self, wood, age):
        """Gold has almost run out in Imperial while there is plenty of food and wood."""
        rules = self.settings["trade"]
        return (age == "imperial" and self.gold is not None and self.gold < rules["gold_below"]
                and (self.food or 0) + (wood or 0) >= rules["others_above"]
                # If there is a pile, the coach says "Sell" instead
                and not self._too_much("food", self.food, age) and not self._too_much("wood", wood, age))

    def _too_much(self, name, amount, age):
        limit = self.settings["spend"].get(age, {}).get(name)
        return limit is not None and amount is not None and amount >= limit

    def _piles(self, wood, age, now):
        """An alarm for each resource that has been above its limit for too long."""
        alarms = []
        stock = {"food": self.food, "wood": wood, "gold": self.gold}
        for name, amount in stock.items():
            if amount is None:
                continue
            if not self._too_much(name, amount, age) or (name == "wood" and self._saving_for_tcs(age)):
                self.piling_up.pop(name, None)
            elif now - self.piling_up.setdefault(name, now) >= self.settings["spend"]["debounce_sec"]:
                # When gold is short it is better to sell than to find something to build
                sell = name != "gold" and self.gold is not None and self.gold < self.settings["market"]["gold_low"]
                buy = name == "gold" and self.food is not None and self.food < self.settings["market"]["food_low"]
                if name == "wood" and not sell and self._wants_building(age):
                    continue  # the wood should go to the building _building_advice asks for
                alarms.append(f"sell_{name}" if sell else "buy_food" if buy else f"spend_{name}")
        return alarms

    def _gold_heavy(self, age, now):
        """Lots of gold and almost no wood. Only over once wood is coming in properly again."""
        rules = self.settings["gold_to_wood"]
        if (age not in ("castle", "imperial") or self.gold is None or self._wood is None
                or self.gold < rules["gold"] or (self.gold_vills.value or 0) < rules["gold_vills"]
                or self._wood >= rules["wood" if self.gold_heavy_since is None else "wood_ok"]):
            self.gold_heavy_since = None
            return False
        if self.gold_heavy_since is None:
            self.gold_heavy_since = now
        return now - self.gold_heavy_since >= rules["debounce_sec"]

    def _wants_building(self, age):
        """Fewer military buildings than the target, a soldier is affordable, and not already said too often in vain."""
        rules, have = self.settings["military"], self.military_buildings
        stock = {"food": self.food, "wood": self._wood, "gold": self.gold}
        return (have < rules["buildings"].get(age, 0)
                and all((stock[k] or 0) >= v for k, v in self.styles[self.style][age].items())
                and self.building_calls.get((age, have), 0) < rules["max_calls"])

    def _building_advice(self, now):
        """The civ's military building: in Feudal until soldiers from it are seen, later until the target is reached."""
        age, rules, style = self.age.value, self.settings["military"], self.styles[self.style]
        start, sound = self.profile["army"]["from"], style["building"]
        if (age in (None, "dark") or AGES.index(age) < AGES.index(start)
                or sound not in self.reminded and start in self.age_reached  # the first one is said by _army_reminders
                or self.building_called is not None and now - self.building_called < rules["repeat_sec"]
                or (self._wood or 0) < rules["building_wood"] or self._saving_for_tcs(age)):
            return []
        if age == "feudal":
            made = any(self.unit_seconds.get(kind) for kind in style["made"])
            calls = self.building_calls.get(age, 0)
            if self.building_called is None or made or calls >= rules["max_calls"] - 1:
                return []
            self.building_calls[age] = calls + 1
        else:
            if not self._wants_building(age):
                return []
            key = (age, self.military_buildings)
            self.building_calls[key] = self.building_calls.get(key, 0) + 1
        self.building_called = now
        return [sound]

    def _can_click(self, age, current):
        if age == "imperial":
            return False
        cost = self.costs[AGES[AGES.index(age) + 1]]
        if age == "dark":  # it costs no gold, and the pop target controls the timing
            return (current >= self.profile["feudal_target_pop"]
                    and (self.food is None or self.food >= cost["food"]))
        return (self.food is not None and self.gold is not None
                and self.food >= cost["food"] and self.gold >= cost["gold"])

    def _short_resource(self, age, current, advancing):
        """The resource that is furthest below the profile's plan in villagers, or None.

        The numbers in the plan are a ratio, scaled to the villagers working right now.
        """
        rules = self.settings["balance"]
        workers = {"food": self.food_vills.value, "wood": self.wood_vills.value,
                   "gold": self.gold_vills.value}
        if not rules["enabled"] or None in workers.values():
            return None
        total = sum(workers.values())
        if total < rules["min_workers"] or total + (self.stone_vills.value or 0) > current:
            return None  # too early, or a misreading
        phase = age
        if advancing:
            phase = {"dark": "to_feudal", "feudal": "to_castle"}.get(age, age)
        plan = self.profile["villagers"][phase]
        scale = total / sum(plan.values())
        missing = {k: plan[k] * scale - workers[k] for k in workers}
        for name, stock in (("food", self.food), ("wood", self._wood), ("gold", self.gold)):
            if self._too_much(name, stock, age):
                missing[name] = 0
        if not advancing and age != "imperial":  # if you already have enough for the click, there is no reason to add more
            cost = self.costs[AGES[AGES.index(age) + 1]]
            for name, stock in (("food", self.food), ("gold", self.gold)):
                if stock is not None and stock >= cost[name]:
                    missing[name] = 0
        if self._saving_for_tcs(age):
            missing["food"] = 0  # more on food needs farms, and the wood should go to TCs first
        worst = max(missing, key=missing.get)
        return worst if missing[worst] >= rules["missing"] else None

    @property
    def extra_tcs_built(self):
        """Seen being placed, or seen working next to the first one."""
        return max(self.tcs_placed, self.tcs - 1)

    def _saving_for_tcs(self, age):
        return (self.strategy["extra_tcs"] > self.extra_tcs_built
                and (age == "castle" or (age == "feudal" and self.castle_click)))

    def _follow_age_up(self, advancing, now):
        """How far along is the age-up? Time only counts while the icon is visible, so pausing the game does not count."""
        up = self.age_up
        if up and not advancing and up["seconds"] != float("inf"):
            up["gone"] += min(now - up["seen"], 2.0)  # a gap in the readings is a pause, not a cancellation
            up["seen"] = now
            if up["gone"] > CLICK_HOLD_SEC:
                self.age_up = None
        if not advancing or self.age.value in (None, "imperial"):
            return
        target = AGES[AGES.index(self.age.value) + 1]
        if up is None or up["to"] != target:
            self.age_up = {"to": target, "seconds": 0.0, "seen": now, "gone": 0.0, "said": set()}
            return
        up["seconds"] += min(now - up["seen"], 2.0)
        up["seen"], up["gone"] = now, 0.0

    def due_plan(self, now):
        """The sounds in order: the split right after the click, and the full plan when most of the way is done."""
        up, rules = self.age_up, self.settings["age_up"]
        if up is None or self.pop.value is None:
            return []
        speed = self.settings["game_speed"] * self.civs[self.civ].get("age_up_speed", 1)
        needed = rules["seconds"][up["to"]] / speed
        if up["seconds"] >= rules["plan_at"] * needed and "plan" not in up["said"]:
            up["said"] |= {"start", "plan"}
            return self._age_plan(up["to"])
        if up["seconds"] >= rules["start_sec"] and "start" not in up["said"]:
            up["said"].add("start")
            save = ["save_wood"] if up["to"] == "castle" and self._saving_for_tcs(self.age.value) else []
            return save + self._split({"feudal": "to_feudal", "castle": "to_castle"}.get(up["to"], "castle"))
        return []

    def next_plan(self):
        """The plan for the next age when the player asks for it. In Imperial it is the plan for Imperial."""
        up = self.age_up
        if up and up["seconds"] != float("inf"):
            up["said"] |= {"start", "plan"}  # so it does not come again by itself
            return self._age_plan(up["to"])
        return self._age_plan(AGES[min(AGES.index(self.age.value or "dark") + 1, len(AGES) - 1)])

    def _age_plan(self, age):
        """The full plan for an age: strategy, buildings, first upgrade, villagers and a war cry."""
        building, start = self.styles[self.style]["building"], self.profile["army"]["from"]
        told = self.reminders + self.profile.get("reminders", []) + self._army_reminders()
        steps = [r["sound"] for r in sorted(told, key=lambda r: r["after_sec"]) if r["age"] == age]
        if self.strategy["extra_tcs"] <= self.extra_tcs_built:
            steps = [s for s in steps if s != "extra_tc"]
        if age == "feudal" and not self.upgrades_done & BLACKSMITH_TECHS:
            steps.append("build_blacksmith")
        if (age != "feudal" and AGES.index(start) <= AGES.index(age)
                and self.military_buildings < self.settings["military"]["buildings"][age]):
            steps.append(building)
        if age == "castle" and not self.civs[self.civ].get("free_ages"):
            steps.append("imperial_buildings")
        steps = self._with_needed(age, steps)
        stone_from = max((self.strategy.get("castle_from", "castle"),
                          self.civs[self.civ].get("castle_from", "castle")), key=AGES.index)
        if age == stone_from and not self.castle_built:
            steps.append("vills_stone")
        if age in self.strategy.get("harass", {}) and AGES.index(start) <= AGES.index(age):
            steps.append("harass")
        upgrade = self._first_upgrade(age)
        return ([f"plan_{age}", f"plan_{self.strategy_key}", *dict.fromkeys(steps)]
                + (["first_upgrade", upgrade] if upgrade else [])
                + self._split(age) + [f"war_cry_{age}"])

    def _with_needed(self, age, steps):
        """Make sure the plan has the buildings the next age requires, and say that they must come first."""
        if self.civs[self.civ].get("free_ages") or age == "imperial":
            return steps
        if age == "feudal":
            counts = [s for s in dict.fromkeys(steps) if s in ("build_range", "build_stable", "build_blacksmith")]
            if len(counts) < 2:
                steps = [*steps, "build_market"]
        return [*steps, "needed_next"]

    def _first_upgrade(self, age):
        civ = self.civs[self.civ]
        skip = self.upgrades_done | {*civ.get("missing", []), *civ.get("free", [])}
        if age == "feudal":
            skip |= self._deferred()
        return next((n for n in self.upgrade_order[self.style].get(age, []) if n not in skip
                     and self.villager_count >= self.upgrades[n].get("villagers", 0)), None)

    def _split(self, phase):
        """The profile's split, scaled to the villagers working right now, as ["plan_split", "food_9", ...]."""
        plan = self.profile["villagers"][phase]
        workers = sum(c.value or 0 for c in (self.food_vills, self.wood_vills, self.gold_vills))
        if workers < self.settings["balance"]["min_workers"]:
            workers = sum(plan.values())
        sounds = []
        for name, share in plan.items():
            count = round(share * workers / sum(plan.values()))
            if count > 20:  # large numbers are said in multiples of five
                count = min(5 * round(count / 5), MAX_SPLIT)
            if count:
                sounds.append(f"{name}_{count}")
        return ["plan_split", *sounds]

    def due_reminders(self, now):
        """One-off reminders a number of seconds after an age-up that we saw ourselves."""
        due = []
        phases = {self.age.value} | ({"to_feudal"} if self.age.value == "dark" else set())
        for r in self.reminders + self.profile.get("reminders", []) + self._army_reminders():
            reached = self.age_reached.get(r["age"])
            if (r["age"] in phases and reached is not None
                    and r["sound"] not in self.reminded and now - reached >= r["after_sec"]):
                self.reminded.add(r["sound"])
                due.append(r["sound"])
                if r["sound"] == self.styles[self.style]["building"]:
                    self.building_called = now
        # Monastery and university (or a Castle) must be ready before Imperial can be clicked
        if (self.age.value == "castle" and not self.castle_built and not self.civs[self.civ].get("free_ages")
                and not self._saving_for_tcs("castle")
                and "imperial_buildings" not in self.reminded
                and (self._wood or 0) >= self.settings["imperial_buildings"]["wood"]):
            self.reminded.add("imperial_buildings")
            due.append("imperial_buildings")
        return due + ([] if due else self._building_advice(now)) + self._boar_advice(now) + self._needed_advice(now) + self._castle_ready(now)

    def _castle_ready(self, now):
        """There is enough stone for a Castle, whatever the strategy. Repeated a few times if it is left lying around."""
        rules, (calls, last) = self.settings["castle"], self.castle_calls
        if self.age.value not in ("castle", "imperial") or (self.stone or 0) < self._castle_stone():
            self.castle_calls = (0, None)
            return []
        if calls >= rules["ready_calls"] or last is not None and now - last < rules["ready_repeat_sec"]:
            return []
        self.castle_calls = (calls + 1, now)
        return ["castle_ready"]

    def _boar_advice(self, now):
        """Dark Age: first boar, Loom and boar number two. Each is said once per match."""
        rules = self.settings["boar"]
        if (self.age.value != "dark" or not self.profile.get("boars") or self.feudal_click is not None
                or self.pop.value is None or self.pop.value[0] > rules["last_pop"]):
            return []
        pop, due = self.pop.value[0], []
        if self.boar_called is None:
            if pop >= rules["first_pop"] and (self.food_vills.value or 0) >= rules["food_vills"]:
                self.boar_called = now
                due.append("boar")
        elif now - self.boar_called >= rules["between_sec"] and "boar_two" not in self.reminded:
            if pop >= rules["loom_pop"] and not self.loom_seen and "loom" not in self.reminded:
                self.reminded.add("loom")
                due.append("loom")
            elif pop >= rules["second_pop"]:
                self.reminded.add("boar_two")
                due.append("boar_two")
        return due

    def _deferred(self):
        """Upgrades that the strategy or a closed map postpones until Castle."""
        maps = [m for m in self.maps.values() if m.get("profile") == self.profile_key]
        return {n for source in (self.strategy, *maps) for n in source.get("defer", [])}

    def next_upgrade(self, order=None):
        """The next upgrade in the order, or None. Without order: economy for civ, strategy and map."""
        age, rules = self.age.value, self.settings["upgrades"]
        if order is None:
            order = self.upgrade_order[self.style].get(age, [])
        saving = self._saving_for_tcs(age)
        for name in order:
            upgrade = self.upgrades[name]
            if (saving and upgrade["wood"] > 0 and name not in ("double_bit_axe", "bow_saw", "wheelbarrow")
                    or name in self.upgrades_done or name in self.civs[self.civ].get("missing", [])
                    or name in self.civs[self.civ].get("free", [])
                    or self.upgrade_calls.get(name, (0, 0))[0] >= rules["max_calls"]
                    or (age == "feudal" and name in self._deferred())
                    or (self.gold_vills.value or 0) < upgrade.get("gold_vills", 0)
                    or self.villager_count < upgrade.get("villagers", 0)):
                continue
            return name
        return None

    def due_upgrade(self, r, now):
        """[name] when the next upgrade is affordable. Repeated until it is seen in the queue.

        Economy and military each have their own order, so one does not wait for the other.
        """
        if (self.last_upgrade_call is not None
                and now - self.last_upgrade_call < self.settings["upgrades"]["gap_sec"]):
            return []
        war = self._war_orders() if self._army_wants_upgrades() else []
        if not r.advancing and self.age.value != "imperial":
            # The resources are needed for the click. The blacksmith is upgraded while advancing
            war = [[n for n in order if n not in SMITHY] for order in war]
        for order in (None, *war):
            due = (self._blacksmith(r, now) if order is not None else []) or self._due_in(order, r, now)
            if due:
                self.last_upgrade_call = now
                return due
        return []

    def _army_wants_upgrades(self):
        """The blacksmith only pays off once there is an army. In Imperial always."""
        least = self.settings["blacksmith"]["army"].get(self.age.value, 0)
        if least == 0:
            return True
        return (self.villagers.value is not None and self.pop.value is not None
                and self.pop.value[0] - self.villager_count >= least)

    def _blacksmith(self, r, now):
        """["build_blacksmith"] once in Feudal, if no upgrade from it has been seen yet."""
        seen = self.upgrades_done & BLACKSMITH_TECHS
        if (self.age.value != "feudal" or self.blacksmith_called is not None or seen
                or (r.wood or 0) < self.settings["blacksmith"]["wood"]):
            return []
        self.blacksmith_called = now
        return ["build_blacksmith"]

    def _due_in(self, order, r, now):
        name, rules = self.next_upgrade(order), self.settings["upgrades"]
        if (order is not None and self.blacksmith_called is not None
                and now - self.blacksmith_called < self.settings["blacksmith"]["build_sec"]):
            return []  # the blacksmith is not finished yet
        if name is None or r.wood is None or self.food is None:
            return []
        upgrade = self.upgrades[name]
        calls, last = self.upgrade_calls.get(name, (0, None))
        waits = (upgrade.get("tc") and r.advancing and self.tcs == 1
                 or last is not None and now - last < rules["repeat_sec"])
        if (waits or r.wood < upgrade["wood"] or (self.gold or 0) < upgrade.get("gold", 0)
                or self.food < upgrade["food"] + rules["keep_food"]):
            return []
        self.upgrade_calls[name] = (calls + 1, now)
        return [name]

    def _needs_farm(self, wood, food_vills, age):
        if not self.farm_enabled or wood is None or food_vills is None:
            return False
        if age == "dark" and self.feudal_click is None:  # farms only after clicking up to Feudal
            return False
        target = self.profile[f"{'feudal' if age == 'dark' else age}_food_vills"]
        return wood >= self.farm_wood(age) and food_vills < target

    def farm_wood(self, age):
        """Wood needed before farms may be mentioned. From the Castle click, saving for TCs comes first."""
        minimum = self.profile["farm_wood_min"]
        missing = self.strategy["extra_tcs"] - self.extra_tcs_built
        if self._saving_for_tcs(age):
            return max(minimum, missing * self._tc_wood() + self.civs[self.civ].get("farm_wood", FARM_WOOD))
        return minimum

    def _tc_wood(self):
        return self.civs[self.civ].get("tc_wood", TC_WOOD)

    def _count_tcs(self, wood, age):
        """A TC is seen as a sudden drop in wood by its price, which also holds in the next reading."""
        price = self._tc_wood()
        can_build = age == "castle" or (age == "feudal" and self.civs[self.civ].get("feudal_tc"))
        if wood is None:
            return
        if self._wood_drop is not None:
            before, after = self._wood_drop
            if abs(wood - after) <= 60:
                self.tcs_placed += round((before - after) / price)
            self._wood_drop = None
        elif can_build and self._wood is not None:
            drop = self._wood - wood
            count = round(drop / price)
            # Some wood is gathered meanwhile, so the drop is typically a bit smaller than the price
            if count in (1, 2) and -20 <= drop - count * price <= 5:
                self._wood_drop = (self._wood, wood)
        self._wood = wood
