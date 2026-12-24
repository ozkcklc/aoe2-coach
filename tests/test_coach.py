import json
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import generate_sounds  # noqa: E402
from audio import AudioManager  # noqa: E402
from game_window import GameWindow, MatchEnd  # noqa: E402
from logic import AGES, SMITHY, Coach, Reading, add_civs, add_maps, civ_names  # noqa: E402
from report import MatchReport  # noqa: E402
from vision import Vision, parse_number, parse_pop  # noqa: E402

CONFIG = add_civs(json.loads((ROOT / "config.json").read_text(encoding="utf-8")),
                  json.loads((ROOT / "civs.json").read_text(encoding="utf-8")))
add_maps(CONFIG, json.loads((ROOT / "maps.json").read_text(encoding="utf-8")))


def reading(**kw):
    base = dict(pop=(10, 25), wood=50, food_vills=20, idle_vills=0, tc_item="villager", age="dark")
    return Reading(**(base | kw))


def run(coach, seconds, start=0.0, **kw):
    """Run the same reading for a while, return the alarms from the last tick."""
    out = []
    for i in range(int(seconds * 2) + 1):
        out = coach.update(reading(**kw), start + i * 0.5)
    return out


@pytest.fixture
def coach():
    return Coach(CONFIG, "arabia_scouts")


def test_all_good_is_silent(coach):
    assert run(coach, 10) == []


@pytest.mark.parametrize("age,pop,expected", [
    ("dark", (12, 15), True), ("dark", (11, 15), False),
    ("feudal", (30, 35), True), ("feudal", (29, 35), False),
    ("castle", (70, 80), True), ("castle", (69, 80), False),
    ("castle", (199, 200), False), ("imperial", (134, 135), True), ("imperial", (116, 135), False), ("imperial", (190, 200), False),
])
def test_house_margin_follows_age(coach, age, pop, expected):
    assert bool({"house", "two_houses"} & set(run(coach, 2, age=age, pop=pop, food_vills=45))) is expected


@pytest.mark.parametrize("docks,free,expected", [(0, 4, False), (1, 6, True), (1, 7, False), (2, 9, True), (2, 10, False), (9, 20, True), (9, 21, False)])
def test_house_comes_earlier_when_more_buildings_work(coach, docks, free, expected):
    """E.g. Nomad: a Town Center and docks making fishing ships."""
    assert ("house" in run(coach, 5, pop=(20, 20 + free), tc_working=1, other_working=docks)) is expected


@pytest.mark.parametrize("civ,age,pop,wood,expected", [
    ("britons", "castle", (74, 80), 100, ["house"]),  # 6 free, 11 with one house: enough
    ("britons", "castle", (75, 80), 100, ["two_houses"]),  # 5 free, 10 with one house: still too few
    ("britons", "castle", (75, 80), 49, ["house"]),  # only wood for one
    ("britons", "castle", (75, 80), None, ["house"]),
    ("britons", "imperial", (193, 195), 100, ["house"]),  # one house reaches 200
    ("incas", "castle", (75, 80), 100, ["house"]),  # their houses have room for 10
    ("incas", "imperial", (145, 150), 100, ["two_houses"]),
    ("huns", "castle", (75, 80), 100, []),
])
def test_two_houses_when_one_is_not_enough(civ, age, pop, wood, expected):
    coach = configured("arabia", civ, "medium")
    alarms = run(coach, 5, age=age, pop=pop, wood=wood, food_vills=45)
    assert [a for a in alarms if "house" in a] == expected


def test_one_and_two_houses_share_the_cooldown():
    now = [0.0]
    audio = AudioManager({"house": 15}, play=lambda *a: None, clock=lambda: now[0])
    assert audio.alarm("house") and not audio.alarm("two_houses")
    now[0] = 16
    assert audio.alarm("two_houses") and not audio.alarm("house")


def test_house_margin_does_not_flicker_between_two_units(coach):
    base = dict(pop=(20, 26), tc_working=1)
    run(coach, 20, other_working=1, **base)
    assert "house" in run(coach, 2, start=20.5, other_working=0, **base)  # the next ship is about to start
    assert "house" not in run(coach, 40, start=23, other_working=0, **base)  # the dock has stopped


@pytest.mark.parametrize("civ,expected", [("huns", False), ("britons", True)])
@pytest.mark.parametrize("age,pop", [("dark", (14, 15)), ("feudal", (34, 35)), ("castle", (79, 80)), ("imperial", (149, 150))])
def test_huns_are_never_told_to_build_a_house(civ, expected, age, pop):
    coach = configured("arabia", civ, "medium")
    assert bool({"house", "two_houses"} & set(run(coach, 10, age=age, pop=pop, food_vills=45))) is expected


def test_single_ocr_misread_gives_no_alarm(coach):
    run(coach, 2)
    assert coach.update(reading(pop=(10, 11)), 2.5) == []
    assert coach.update(reading(), 3.0) == []


def test_tc_idle_needs_debounce(coach):
    run(coach, 1)  # pop must be confirmed before the timer can start
    assert run(coach, 2, start=1.5, tc_item=None) == []
    assert coach.update(reading(tc_item=None), 4.0) == ["villager"]


@pytest.mark.parametrize("item", ["loom", "wheelbarrow", "town_watch"])
def test_tc_research_is_not_idle(coach, item):
    assert run(coach, 10, tc_item=item) == []


def test_no_tc_alarm_without_villager_icon():
    assert run(Coach(CONFIG, "arabia_scouts", tc_alarm=False), 10, tc_item=None) == []


def test_click_up_stops_after_click(coach):
    assert run(coach, 2, pop=(19, 25)) == ["click_up"]
    assert run(coach, 5, start=3, pop=(19, 25), tc_item="unknown", age=None, advancing=True) == []
    # The icon is gone, but the age icon is not confirmed yet
    assert run(coach, 5, start=8.5, pop=(19, 25)) == []
    assert run(coach, 30, start=14, pop=(19, 25), age="feudal") == []


def test_next_age_text_right_after_click_is_ignored(coach):
    """The text says Feudal a few seconds before the red bar is visible."""
    run(coach, 2, pop=(19, 25))
    run(coach, 2, start=2.5, pop=(19, 25), age="feudal")
    assert run(coach, 60, start=5, pop=(19, 25), age=None, tc_item="unknown", advancing=True) == []
    assert coach.age.value == "dark"


def test_idle_villager(coach):
    run(coach, 1)
    assert run(coach, 4, start=1.5, idle_vills=1) == []
    assert coach.update(reading(idle_vills=1), 6.0) == ["idle"]


def test_farm_rules(coach):
    low = dict(food_vills=5, wood=120)
    assert run(coach, 3, **low) == []  # Dark Age, scouts
    assert run(coach, 4, start=4, age="feudal", **low) == ["farm"]
    assert run(coach, 3, start=8.5, age="feudal", food_vills=5, wood=119) == []
    coach.farm_enabled = False
    assert run(coach, 3, start=12, age="feudal", **low) == []


@pytest.mark.parametrize("profile", list(CONFIG["profiles"]))
def test_no_farms_before_feudal_click(profile):
    coach = Coach(CONFIG, profile)
    low = dict(food_vills=2, wood=500)
    assert run(coach, 30, **low) == []
    assert run(coach, 3, start=31, tc_item="unknown", age=None, advancing=True, **low) == ["farm"]
    assert "farm" in run(coach, 3, start=35, **low)  # still Dark, but clicked


def test_wood_is_saved_for_two_tcs_from_castle_click(coach):
    low = dict(food_vills=5)
    run(coach, 2)
    assert run(coach, 5, start=2.5, age="feudal", wood=300, **low) == ["farm"]
    up = dict(age=None, advancing=True, tc_item="unknown")
    assert run(coach, 5, start=8, wood=609, **up, **low) == []
    assert run(coach, 5, start=14, wood=610, **up, **low) == ["farm"]
    assert run(coach, 6, start=20, age="castle", wood=600, **low) == []
    assert run(coach, 2, start=27, age="castle", wood=330, **low) == []  # first TC (600 -> 330)
    assert coach.tcs_placed == 1
    assert run(coach, 2, start=30, age="castle", wood=335, **low) == ["farm"]
    assert run(coach, 2, start=33, age="castle", wood=60, **low) == []  # second TC
    assert coach.tcs_placed == 2
    assert run(coach, 2, start=36, age="castle", wood=130, **low) == ["farm"]


def test_misread_or_other_building_is_not_a_tc(coach):
    run(coach, 2)
    run(coach, 5, start=2.5, age="castle", wood=600)
    coach.update(reading(age="castle", wood=325), 8)  # one misreading
    run(coach, 2, start=8.5, age="castle", wood=600)
    run(coach, 2, start=11, age="castle", wood=425)  # stable: 175 wood
    assert coach.tcs_placed == 0


def feudal(coach, seconds=10, start=2.5, **kw):
    if start == 2.5:
        run(coach, 2)
    return run(coach, seconds, start=start, age="feudal", **kw)


def test_click_feudal_needs_food(coach):
    assert run(coach, 3, pop=(19, 25), food=499) == []
    assert run(coach, 3, start=4, pop=(19, 25), food=500) == ["click_up"]


@pytest.mark.parametrize("civ,age,food,gold,expected", [
    ("standard", "feudal", 800, 200, ["click_castle"]), ("standard", "feudal", 799, 500, []),
    ("standard", "feudal", 900, 199, []),
    ("standard", "castle", 1000, 800, ["click_imperial"]), ("standard", "castle", 1000, 799, []),
    ("byzantines", "castle", 667, 533, ["click_imperial"]), ("standard", "castle", 667, 533, []),
])
def test_click_next_age(civ, age, food, gold, expected):
    config = {**CONFIG, "settings": {**CONFIG["settings"], "civ": civ}}
    coach = Coach(config, "arabia_scouts")
    assert run(coach, 10, age=age, food=food, gold=gold, food_vills=30) == expected
    assert run(coach, 5, start=11, age=None, food=food, gold=gold, food_vills=30, advancing=True) == []


def test_balance(coach):
    # Scouts in Feudal: 15 food, 10 wood, 3 gold
    good = dict(pop=(30, 45), food_vills=15, wood_vills=10, gold_vills=3, food=300, gold=50)
    assert feudal(coach, 30, **good) == []
    bad = good | dict(wood_vills=13, gold_vills=0)
    assert run(coach, 14, start=33, age="feudal", **bad) == []  # must hold for 15 sec.
    assert run(coach, 4, start=47.5, age="feudal", **bad) == ["vills_gold"]
    assert run(coach, 4, start=52, age="feudal", **(bad | dict(gold=200))) == []  # enough gold for Castle
    assert run(coach, 20, start=57, age="feudal", **(bad | dict(pop=(20, 45)))) == []  # more villagers than pop


def test_balance_wants_wood_not_food_on_the_way_to_castle(coach):
    base = dict(pop=(33, 45), gold_vills=4, wood=100, tc_item="unknown", advancing=True)
    feudal(coach, **{**base, "advancing": False, "tc_item": "villager"}, food_vills=15, wood_vills=10)
    up = dict(base, age=None)
    assert run(coach, 25, start=15, food_vills=22, wood_vills=5, **up) == ["vills_wood"]
    assert run(coach, 25, start=41, food_vills=5, wood_vills=20, **up) == []


@pytest.mark.parametrize("profile", ["nomad", "african_clearing"])
def test_nomad_is_silent_until_first_tc_works(profile):
    coach = Coach(CONFIG, profile)
    start = dict(pop=(4, 5), food_vills=2)
    assert run(coach, 60, tc_item=None, **start) == []
    run(coach, 3, start=61, **start)
    assert run(coach, 5, start=65, tc_item=None, **start) == ["house", "villager"]


def test_every_profile_is_complete():
    for p in CONFIG["profiles"].values():
        assert set(p["villagers"]) == {"dark", "to_feudal", "feudal", "to_castle", "castle", "imperial"}
        assert {"feudal", "castle"} <= set(p["army"])


def with_civ(name, profile="arabia_scouts"):
    coach = Coach(CONFIG, profile)
    assert not coach.see_civ(name)
    assert coach.see_civ(name)
    return coach


def test_civ_picks_arabia_strategy():
    assert with_civ("mayans").profile_key == "arabia_archers"
    assert with_civ("britons").profile_key == "arabia_archers"
    assert with_civ("lithuanians", "arabia_archers").profile_key == "arabia_scouts"
    assert with_civ("mayans", "hideout").profile_key == "hideout"
    coach = with_civ("cumans")
    assert not coach.see_civ("mayans") and coach.civ == "cumans"  # locked, even if an enemy is selected


def test_briton_tcs_are_cheaper():
    coach = with_civ("britons")
    run(coach, 2)
    run(coach, 6, start=2.5, age="castle", wood=330)
    assert coach.farm_wood("castle") == 2 * 138 + 60
    run(coach, 2, start=9, age="castle", wood=195)
    assert coach.tcs_placed == 1
    assert with_civ("teutons").civs["teutons"]["farm_wood"] == 36


def test_army_starts_in_feudal_on_open_map(coach):
    base = dict(pop=(30, 45), villagers=27, food=200, food_vills=15, other_working=0, age="feudal")
    run(coach, 2)
    assert run(coach, 60, start=2.5, **base) == []
    assert run(coach, 15, start=63, **base) == ["army"]
    assert run(coach, 10, start=79, **(base | dict(other_working=1))) == []
    assert run(coach, 32, start=90, **(base | dict(villagers=22))) == []  # the army is big enough
    assert run(coach, 30, start=121, **(base | dict(food=60))) == []  # cannot afford it


def test_army_waits_for_castle_on_closed_map():
    coach = Coach(CONFIG, "arena_fast_castle")
    base = dict(pop=(30, 60), villagers=29, food=200, gold=100, food_vills=30, other_working=0)
    run(coach, 2)
    assert run(coach, 120, start=2.5, age="feudal", **base) == []
    run(coach, 60, start=123, age="castle", **base)
    assert run(coach, 25, start=184, age="castle", **base) == ["army"]


def test_military_building_reminders():
    coach = with_civ("mayans")
    run(coach, 2)
    run(coach, 6, start=2.5, age=None, advancing=True)
    assert coach.due_reminders(8.5) == ["build_barracks"]
    run(coach, 4, start=9, age="feudal")
    assert "build_range" in coach.due_reminders(30)


def configured(*setup):
    coach = Coach(CONFIG, "arabia_scouts")
    coach.configure(**dict(zip(("map", "civ", "strategy"), setup)))  # same keys as the start window
    return coach


def test_strategy_changes_the_plan():
    plan = {k: configured("arabia", "mayans", k) for k in CONFIG["strategies"]}
    assert all(c.profile_key == "arabia_archers" for c in plan.values())
    assert [plan[k].profile["feudal_target_pop"] for k in ("aggressive", "medium", "defensive")] == [19, 20, 22]
    assert [plan[k].profile["army"]["from"] for k in ("aggressive", "medium", "defensive")] == ["feudal", "feudal", "castle"]
    assert [plan[k].profile["army"]["castle"] for k in ("aggressive", "medium", "defensive")] == [30, 20, 12]
    assert plan["aggressive"].farm_wood("castle") == 175 or plan["aggressive"].farm_wood("castle") == 275 + 60
    assert plan["medium"].farm_wood("castle") == 2 * 275 + 60


def test_closed_map_never_attacks_in_feudal():
    assert configured("arena", "teutons", "aggressive").profile["army"]["from"] == "castle"
    assert configured("nomad", "teutons", "aggressive").profile["army"] == {"from": "feudal", "feudal": 12, "castle": 30, "imperial": 200}


def test_every_combination_works():
    kinds = {json.dumps({k: v for k, v in m.items() if k != "label"}): key for key, m in CONFIG["maps"].items()}
    assert len(kinds) >= 7
    for m in kinds.values():  # one map of each kind; the rest are exactly alike
        for civ in ["auto", *(k for k, c in CONFIG["civs"].items() if "label" in c)]:
            for strategy in CONFIG["strategies"]:
                coach = configured(m, civ, strategy)
                for age in ("dark", "feudal", "castle", "imperial"):
                    run(coach, 5, age=age, villagers=9, other_working=0, food=2000, gold=2000)
                    coach.due_reminders(1000)
                assert coach.civ_known is (civ != "auto")


def test_chosen_civ_survives_new_match():
    coach = configured("hideout", "britons", "medium")
    coach.reset()
    assert coach.civ == "britons" and coach.profile_key == "hideout"


def test_last_setup_ignores_unknown_choices(tmp_path, monkeypatch):
    import setup_window
    monkeypatch.setattr(setup_window, "SAVED", tmp_path / "x.json")
    assert setup_window.load_last(CONFIG) == {"map": "arabia", "civ": "auto", "strategy": "medium", "speed": "1.7", "language": "en"}
    (tmp_path / "x.json").write_text('{"map": "arena", "civ": "does not exist"}', encoding="utf-8")
    assert setup_window.load_last(CONFIG) == {"map": "arena", "civ": "auto", "strategy": "medium", "speed": "1.7", "language": "en"}


def test_imperial_is_not_silent(coach):
    """From a real match: 134/135 pop, 3418 wood and no alarms."""
    base = dict(age="imperial", pop=(134, 135), food=413, gold=500, food_vills=45, wood_vills=25,
                gold_vills=30, villagers=105, other_working=3)
    assert run(coach, 30, wood=3418, **base) == ["two_houses"]
    calm = base | dict(pop=(134, 160), wood=300)
    assert run(coach, 30, start=31, **calm) == []
    assert run(coach, 30, start=62, **(calm | dict(other_working=0))) == ["army"]
    assert run(coach, 30, start=93, **(calm | dict(idle_vills=2))) == ["idle"]
    assert run(coach, 30, start=124, **(calm | dict(tc_item=None))) == ["villager"]
    assert run(coach, 30, start=155, **(calm | dict(gold_vills=10, food_vills=65))) == ["vills_gold"]


def test_imperial_builds_army_until_200_pop(coach):
    base = dict(age="imperial", food=500, gold=500, wood=300, food_vills=45, wood_vills=25, gold_vills=30,
                villagers=105, other_working=0)
    run(coach, 60, pop=(150, 200), **base)
    assert run(coach, 25, start=61, pop=(194, 200), **base) == ["army"]
    assert run(coach, 25, start=87, pop=(200, 200), **base) == ["attack"]
    assert run(coach, 25, start=113, pop=(150, 150), **base) == ["two_houses"]


def test_trade_when_gold_runs_out(coach):
    base = dict(age="imperial", pop=(150, 200), food=700, food_vills=45, wood_vills=25, gold_vills=30, other_working=1)
    assert run(coach, 25, gold=100, wood=600, **base) == []
    assert run(coach, 10, start=26, gold=100, wood=600, **base) == ["trade"]
    assert run(coach, 40, start=37, gold=400, wood=600, **base) == []
    assert run(coach, 40, start=78, gold=100, wood=100, **base) == []  # everything is missing, so it is not trade


def test_wood_is_not_called_a_pile_while_saving_for_tcs(coach):
    run(coach, 30, age="castle", wood=950, food_vills=30)
    assert "spend_wood" not in run(coach, 5, start=31, age="castle", wood=950, food_vills=30)
    coach.tcs_placed = 2
    assert "spend_wood" in run(coach, 30, start=37, age="castle", wood=950, food_vills=30)


def test_koylu_stops_at_max_villagers(coach):
    base = dict(age="imperial", pop=(150, 190), tc_item=None, food_vills=45, wood_vills=25, gold_vills=30, other_working=1)
    assert run(coach, 10, villagers=107, **base) == ["villager"]
    assert run(coach, 10, start=11, villagers=108, **base) == []
    assert run(coach, 10, start=22, villagers=100, **base) == ["villager", "protect"]  # lost villagers: say it again


def test_too_low_total_is_not_trusted(coach):
    run(coach, 3, food_vills=37, wood_vills=22, gold_vills=47, villagers=16, pop=(134, 200))
    assert coach.villager_count == 106


def upgrades(coach, age, start, seconds=400, **kw):
    """The order of upgrades when each is made as soon as it is said."""
    said, techs = [], ()
    for i in range(seconds * 2):
        r = reading(**(dict(age=age, pop=(40, 60), food=700, wood=700, gold=100, gold_vills=8, villagers=60, techs=techs) | kw))
        coach.update(r, start + i / 2)
        due = coach.due_upgrade(r, start + i / 2)
        said += due
        techs = tuple(due)
    return said


def test_upgrade_order_follows_civ_and_strategy():
    order = {}
    for civ, strategy, m in (("mayans", "medium", "arabia"), ("lithuanians", "medium", "arabia"),
                             ("mayans", "aggressive", "arabia"), ("teutons", "medium", "arena")):
        coach = configured(m, civ, strategy)
        run(coach, 2)
        order[civ, strategy] = upgrades(coach, "feudal", 3)
        coach.tcs_placed = 2
        castle = upgrades(coach, "castle", 500)
        assert castle[0] == "bow_saw" and "gold_shaft" not in castle  # does not exist for the three civs
        assert "wheelbarrow" in order[civ, strategy] + castle
        late = set(upgrades(coach, "imperial", 1000))
        assert late & set(CONFIG["upgrade_order"]["archers"]["imperial"]) == {"two_man_saw", "crop_rotation"}
    assert order["mayans", "medium"] == ["double_bit_axe", "wheelbarrow", "gold_mining", "horse_collar"]
    assert order["lithuanians", "medium"] == ["double_bit_axe", "wheelbarrow", "horse_collar", "gold_mining"]
    assert order["mayans", "aggressive"] == ["double_bit_axe", "wheelbarrow", "gold_mining", "horse_collar"]
    assert order["teutons", "medium"] == ["double_bit_axe", "wheelbarrow", "horse_collar"]


def test_upgrade_waits_for_resources_and_gives_up_after_two_calls(coach):
    run(coach, 2)
    feudal(coach, food=149, wood=500)
    r = reading(age="feudal", food=149, wood=500)
    assert coach.due_upgrade(r, 20) == []
    coach.food = 150
    assert [coach.due_upgrade(r, t) for t in (20, 40, 50, 80)] == [["double_bit_axe"], [], [], ["double_bit_axe"]]
    assert coach.next_upgrade() == "horse_collar"


def test_wood_goes_to_tcs_before_other_castle_upgrades(coach):
    run(coach, 2)
    assert upgrades(coach, "castle", 3, 100) == ["double_bit_axe", "wheelbarrow", "bow_saw"]


def test_started_mid_game_skips_old_upgrades(coach):
    coach.tcs_placed = 2
    assert upgrades(coach, "castle", 0, 100)[0] == "bow_saw"


@pytest.mark.parametrize("food,wood,gold,expected", [
    (500, 1300, 200, ["sell_wood"]), (1600, 300, 200, ["sell_food"]), (500, 1300, 900, []),
    (100, 300, 1600, ["buy_food"]), (900, 300, 1600, ["spend_gold"]),
])
def test_market_advice(coach, food, wood, gold, expected):
    base = dict(age="imperial", pop=(150, 200), food_vills=45, wood_vills=25, gold_vills=30, other_working=1)
    assert run(coach, 45, food=food, wood=wood, gold=gold, **base) == expected


CASTLE = dict(age="castle", pop=(70, 95), food_vills=26, wood_vills=18, gold_vills=18, villagers=62,
              wood=100, food=300, gold=300, other_working=1)


def test_stone_and_castle_after_the_tcs():
    coach = configured("arabia", "britons", "medium")
    run(coach, 2)
    low = CASTLE | dict(stone=0, stone_vills=0)
    assert run(coach, 60, start=2.5, **low) == []  # TCs first
    coach.tcs_placed = 2
    assert run(coach, 20, start=63, **low) == ["vills_stone"]
    mining = CASTLE | dict(stone_vills=8, wood_vills=16, villagers=68)
    assert run(coach, 20, start=84, stone=300, **mining) == []
    assert run(coach, 20, start=105, stone=660, **mining) == []
    assert run(coach, 20, start=126, stone=25, **mining) == ["stone_done"] and coach.castle_built
    assert run(coach, 20, start=147, stone=40, **(mining | dict(stone_vills=0))) == []


def test_church_and_university_before_imperial():
    coach = configured("arabia", "britons", "medium")
    run(coach, 2)
    run(coach, 6, start=2.5, **(CASTLE | dict(wood=500)))
    assert "imperial_buildings" not in coach.due_reminders(9)  # TCs first
    coach.tcs_placed = 2
    assert "imperial_buildings" in coach.due_reminders(9.5)
    assert "imperial_buildings" not in coach.due_reminders(10)  # only once


def test_stuck_imperial_click_points_to_missing_buildings(coach):
    rich = CASTLE | dict(food=1100, gold=900)
    assert "click_imperial" in run(coach, 15, **rich)
    late = run(coach, 20, start=15.5, **rich)
    assert "imperial_buildings" in late and "click_imperial" not in late
    coach.castle_built = True
    assert "click_imperial" in run(coach, 5, start=36, **rich)


def test_castle_waits_when_aggressive_or_cumans():
    for civ, strategy in (("britons", "aggressive"), ("cumans", "medium")):
        coach = configured("arabia", civ, strategy)
        run(coach, 2)
        coach.tcs_placed = 2
        assert "vills_stone" not in run(coach, 40, start=2.5, stone=0, stone_vills=0, **CASTLE)
        late = CASTLE | dict(age="imperial", pop=(70, 120))
        assert "vills_stone" in run(coach, 40, start=43, stone=0, stone_vills=0, **late)


def test_tc_cost_or_misread_is_not_a_castle(coach):
    run(coach, 3, stone=700, **CASTLE)
    coach.update(reading(stone=50, **CASTLE), 4)  # one misreading
    run(coach, 2, start=4.5, stone=700, **CASTLE)
    run(coach, 2, start=7, stone=600, **CASTLE)  # a TC costs 100
    assert not coach.castle_built


def test_working_tcs_count_as_placed():
    coach = configured("arabia", "britons", "medium")
    run(coach, 2)
    run(coach, 10, start=2.5, tc_working=3, **CASTLE)
    assert coach.farm_wood("castle") == coach.profile["farm_wood_min"]


def test_blacksmith_and_university_in_imperial():
    said = {}
    for civ in ("britons", "teutons", "lithuanians"):
        coach = configured("arabia", civ, "medium")
        run(coach, 2)
        kind = CONFIG["styles"][coach.style]["type"]
        war = [n for n in CONFIG["war_order"][kind]["imperial"] if not CONFIG["upgrades"][n].get("unit")]
        said[civ] = [n for n in upgrades(coach, "imperial", 3, gold=700) if n in war]
    assert said["britons"] == ["fletching", "bodkin_arrow", "ballistics", "bracer", "chemistry",
                               "padded_archer", "leather_archer", "ring_archer"]  # no Thumb Ring
    assert said["teutons"] == ["bloodlines", "scale_barding", "chain_barding", "forging", "iron_casting",
                               "plate_barding", "blast_furnace"]  # no Husbandry
    assert "blast_furnace" not in said["lithuanians"]  # not in their tech tree


def test_war_upgrades_need_gold_and_skip_what_is_seen(coach):
    run(coach, 2)
    assert not set(upgrades(coach, "imperial", 3, 60, gold=100)) & {"chain_barding", "iron_casting"}
    coach = Coach(CONFIG, "arabia_scouts")
    run(coach, 2)
    run(coach, 5, start=3, age="imperial", techs=("chain_barding",))
    assert {"scale_barding", "chain_barding"} <= coach.upgrades_done


def building_calls(coach, seconds, start=3.0, sound="build_range", **kw):
    said = []
    for i in range(int(seconds * 2)):
        now = start + i / 2
        coach.update(reading(**kw), now)
        said += [now] * coach.due_reminders(now).count(sound)
    return said


CASTLE_ARMY = dict(age="castle", pop=(60, 90), food=300, gold=300, wood=200, villagers=45, other_working=1)


def test_military_buildings_in_castle_wait_for_tcs_and_stop_at_three():
    def said(tcs=2, seconds=100, **kw):
        coach = configured("arabia", "britons", "medium")
        run(coach, 2)
        coach.reminded.add("build_range")
        coach.tcs_placed = tcs
        return len(building_calls(coach, seconds, **(CASTLE_ARMY | kw)))
    assert said() == 2  # one minute apart
    assert said(tcs=0) == 0
    assert said(wood=170) == 0 and said(gold=20) == 0
    assert said(seconds=400) == 3  # does not keep going when it does not help
    assert said(other_working=3) == 0
    assert said(age="imperial", other_working=3) == 2


@pytest.mark.parametrize("civ, sound", [("britons", "build_range"), ("teutons", "build_stable")])
def test_building_follows_the_civ(civ, sound):
    coach = configured("arabia", civ, "medium")
    coach.tcs_placed = 2
    run(coach, 2)
    assert building_calls(coach, 30, sound=sound, **(CASTLE_ARMY | dict(age="imperial")))


@pytest.mark.parametrize("evidence", ["production", "placed"])
def test_spend_wood_only_after_eight_buildings(coach, evidence):
    base = dict(age="imperial", pop=(150, 200), food=500, gold=900, food_vills=45, wood_vills=25, gold_vills=30)
    assert run(coach, 30, wood=1500, other_working=3, **base) == []
    if evidence == "production":
        assert run(coach, 30, start=31, wood=1500, other_working=8, **base) == ["spend_wood"]
        return
    wood, now = 3000, 31
    for _ in range(8):
        run(coach, 1, start=now, wood=wood, other_working=3, **base)
        wood -= 170
        now += 1.5
    run(coach, 25, start=now, wood=wood, other_working=3, **base)
    assert coach.military_placed == 8
    assert run(coach, 5, start=now + 25.5, wood=wood, other_working=3, **base) == ["spend_wood"]


@pytest.mark.parametrize("units, wood, expected", [((), 300, 3), (("archers",), 300, 1), (("spearmen",), 300, 3),
                                                   ((), 100, 1)])
def test_range_is_repeated_in_feudal_until_archers_are_seen(units, wood, expected):
    coach = configured("arabia", "britons", "aggressive")
    run(coach, 2)
    said = building_calls(coach, 400, age="feudal", pop=(25, 40), wood=wood, units=units)
    assert len(said) == expected and all(b - a >= 60 for a, b in zip(said, said[1:]))


def test_move_villagers_from_gold_to_wood():
    base = dict(age="castle", pop=(100, 130), food=400, gold=2300, food_vills=29, wood_vills=14, gold_vills=25,
                villagers=79, other_working=1)
    def alarms(age="castle", **kw):
        coach = configured("arabia", "britons", "aggressive")
        run(coach, 2)
        coach.tcs_placed = 2
        return run(coach, 40, start=3, **(base | dict(age=age, wood=60) | kw)), coach
    said, coach = alarms()
    assert "gold_to_wood" in said and not {"vills_wood", "vills_gold", "spend_gold"} & set(said)
    assert "gold_to_wood" in run(coach, 10, start=44, **(base | dict(wood=250)))  # a small fluctuation
    assert "gold_to_wood" not in run(coach, 10, start=55, **(base | dict(wood=320)))
    assert "gold_to_wood" in alarms("imperial")[0]
    for calm in (dict(wood=400), dict(gold=900), dict(gold_vills=8), dict(age="feudal")):
        assert "gold_to_wood" not in alarms(**calm)[0]


def test_attack_at_full_pop_replaces_spend(coach):
    base = dict(age="imperial", food=5000, gold=5000, wood=7000, food_vills=45, wood_vills=25, gold_vills=30, other_working=9)
    run(coach, 30, pop=(190, 200), **base)
    assert run(coach, 10, start=31, pop=(199, 200), **base)[0] != "attack"
    assert run(coach, 10, start=42, pop=(199, 200), **base) == ["attack"]
    assert "attack" not in run(coach, 10, start=53, pop=(170, 200), **base)


def test_aggressive_harasses_when_army_is_ready():
    army = dict(age="feudal", pop=(36, 50), villagers=30, food_vills=18, wood_vills=8, gold_vills=4, other_working=1)
    for m, strategy, expected in (("arabia", "aggressive", True), ("arabia", "medium", False),
                                  ("arabia", "defensive", False), ("arena", "aggressive", False)):
        coach = configured(m, "lithuanians", strategy)
        run(coach, 2)
        assert ("harass" in run(coach, 10, start=2.5, **army)) is expected, (m, strategy)
    coach = configured("arabia", "lithuanians", "aggressive")
    run(coach, 2)
    assert "harass" not in run(coach, 10, start=2.5, **(army | dict(pop=(34, 50))))


def test_defensive_guides_walls_and_spearmen():
    for m, expected in (("arabia", ["close_wall", "build_tight", "spearmen"]), ("arena", ["build_tight", "spearmen"])):
        coach = configured(m, "teutons", "defensive")
        run(coach, 2)
        run(coach, 5, start=3, age="feudal")
        said = [n for t in range(8, 120) for n in coach.due_reminders(t)]
        assert [n for n in said if n in ("wall", "close_wall", "build_tight", "spearmen")] == expected


def test_lost_villagers_give_warning(coach):
    base = dict(age="castle", pop=(70, 95), food_vills=26, wood_vills=18, gold_vills=10)
    assert "protect" not in run(coach, 10, villagers=60, **base)
    assert "protect" not in run(coach, 5, start=11, villagers=58, **base)
    assert "protect" in run(coach, 5, start=17, villagers=56, **base)
    assert "protect" not in run(coach, 40, start=23, villagers=56, **base)
    assert "protect" not in run(coach, 5, start=64, villagers=6, **base)  # misreading


COUNTERS = json.loads((ROOT / "counters.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("civ,age,enemy,expected", [
    ("britons", "castle", "Elite Skirmisher", "knights"), ("britons", "imperial", "Onager", "knights"),
    ("britons", "castle", "Scorpion", "knights"), ("britons", "feudal", "Skirmisher", "scouts"),
    ("britons", "castle", "Knight", "pikemen"), ("mayans", "castle", "Elite Skirmisher", "eagles"),
    ("lithuanians", "castle", "Pikeman", "archers"), ("teutons", "castle", "Crossbowman", "skirmishers"),
    ("teutons", "castle", "Monk", "knights"), ("cumans", "castle", "Monk", "light_cavalry"),
    ("cumans", "imperial", "Mangudai", "skirmishers"), ("mayans", "castle", "Camel Rider", "archers"),
])
def test_counter_units(civ, age, enemy, expected):
    coach = configured("arabia", civ, "medium")
    run(coach, 2)
    run(coach, 5, start=3, age=age)
    assert coach.counter(COUNTERS[enemy]) == expected


def test_every_unit_has_a_counter_with_sound():
    for civ in CONFIG["civs"]:
        coach = Coach(CONFIG, "arabia_scouts")
        coach.civ = civ
        for age in ("feudal", "imperial"):
            coach.age.value = age
            for enemy, weak in COUNTERS.items():
                unit = coach.counter(weak)
                assert unit is None or f"counter_{unit}" in CONFIG["settings"]["cooldowns"], enemy
                # Only mangonels help against Hussite Wagons, and four civs lack them. Then the coach stays silent
                assert unit or age == "feudal" or weak == ["mangonels"], (civ, enemy)
                assert unit is None or AGES.index(CONFIG["civs"][civ]["unit_ages"][unit]) <= AGES.index(age)


def test_knows_own_units_from_enemy(coach):
    enemy = ("richard", "franks")
    assert not coach.is_enemy(enemy)  # does not know yet who the player is
    for owner in (("oz", "britons"),) * 4 + (("0z", "britons"), enemy):
        coach.see_owner(owner)
    assert coach.is_enemy(enemy) and coach.is_enemy(("richard", "britons"))
    assert not coach.is_enemy(("oz", "britons")) and not coach.is_enemy(("oz", "brltons"))
    assert not coach.is_enemy(None)


def test_expects_enemy_answer_once_per_age():
    army = dict(age="castle", pop=(80, 100), villagers=60, food_vills=26, wood_vills=18, gold_vills=16)
    for civ, expected in (("britons", "mix_knights"), ("mayans", "mix_eagles"), ("teutons", "mix_skirmishers")):
        coach = configured("arabia", civ, "medium")
        run(coach, 2)
        run(coach, 10, start=3, **army)
        assert coach.expected_counter(20) == []
        assert [s for t in range(90, 200) for s in coach.expected_counter(t)] == [expected]


@pytest.mark.parametrize("civ,feudal,castle", [
    ("britons", ["fletching", "padded_archer"], ["bodkin_arrow", "ballistics", "leather_archer"]),
    ("lithuanians", ["scale_barding", "forging"], ["bloodlines", "chain_barding", "iron_casting", "husbandry"]),
    ("mayans", ["fletching", "padded_archer"], ["bodkin_arrow", "ballistics", "leather_archer", "thumb_ring"]),
])
def test_blacksmith_follows_the_army(civ, feudal, castle):
    coach = configured("arabia", civ, "medium")
    run(coach, 2)
    war = {n for t in CONFIG["war_order"].values() for o in t.values() for n in o} | {"build_blacksmith"}
    said = upgrades(coach, "feudal", 3, 100, villagers=38)  # only 2 soldiers
    assert not war & set(said)
    said = upgrades(coach, "feudal", 200, villagers=30, advancing=True)
    assert [n for n in said if n in war] == ["build_blacksmith"] + feudal
    coach.tcs_placed = 2
    said = upgrades(coach, "castle", 700, villagers=30, gold=300, advancing=True)
    assert [n for n in said if n in war] == castle


def test_forgotten_upgrade_comes_back_in_castle():
    coach = configured("arabia", "britons", "medium")
    run(coach, 2)
    said = []
    for age, start in (("feudal", 3), ("castle", 603)):
        for i in range(1000):  # listens, but never does it
            r = reading(age=age, pop=(40, 60), food=700, wood=700, gold=300, villagers=30, advancing=True)
            coach.update(r, start + i / 2)
            said += [(age, n) for n in coach.due_upgrade(r, start + i / 2) if n in ("fletching", "build_blacksmith")]
    assert said == [("feudal", "build_blacksmith")] + [("feudal", "fletching")] * 2 + [("castle", "fletching")]


def test_upgrades_follow_the_army_you_make():
    """Britons normally make archers, but here knights are made: so those are what should be upgraded."""
    coach = configured("arabia", "britons", "medium")
    run(coach, 2)
    coach.tcs_placed = 2
    run(coach, 20, start=3, age="castle", units=("knights", "knights"))
    assert coach.army_types() == ["knights"]
    war = {n for t in CONFIG["war_order"].values() for o in t.values() for n in o}
    said = upgrades(coach, "castle", 24, 300, gold=700, villagers=30, units=("knights",), advancing=True)
    assert [n for n in said if n in war] == ["scale_barding", "chain_barding", "forging", "iron_casting", "husbandry"]
    said = upgrades(coach, "imperial", 330, 300, gold=700, villagers=30, units=("knights",))
    assert [n for n in said if n in war] == ["cavalier", "plate_barding", "blast_furnace"]  # Britons do not have Paladin


def test_two_types_are_both_upgraded_and_old_ones_fade():
    coach = configured("arabia", "cumans", "medium")
    run(coach, 2)
    run(coach, 60, start=3, age="castle", units=("knights", "knights", "skirmishers"))
    assert coach.army_types() == ["knights", "skirmishers"]
    run(coach, 900, start=64, age="castle", units=("archers",))
    assert coach.army_types() == ["archers"]


def test_all_civs_from_the_tech_tree():
    aztecs = CONFIG["civs"]["aztecs"]  # checked against a real screenshot
    assert {"ring_archer", "scale_barding", "chain_barding", "plate_barding"} <= set(aztecs["missing"])
    assert not {"padded_archer", "fletching", "bracer", "blast_furnace", "plate_mail"} & set(aztecs["missing"])
    assert aztecs["fast_unit"] == "eagles"
    assert CONFIG["civs"]["britons"]["tc_wood"] == 138 and "crop_rotation" in CONFIG["civs"]["britons"]["missing"]
    for kind, ages in CONFIG["war_order"].items():
        for names in ages.values():
            assert set(names) <= set(CONFIG["upgrades"]), kind


def test_advice_is_never_ahead_of_the_age():
    """The ages in config.json are checked against the game's tech trees by make_civs.py."""
    for orders in (CONFIG["upgrade_order"], CONFIG["war_order"]):
        for kind, ages in orders.items():
            for age, names in ages.items():
                for name in names:
                    assert AGES.index(CONFIG["upgrades"][name]["age"]) <= AGES.index(age), (kind, age, name)
    for civ, data in CONFIG["civs"].items():
        for name, age in data.get("upgrade_ages", {}).items():
            assert AGES.index(age) < AGES.index(CONFIG["upgrades"][name]["age"]), (civ, name)


@pytest.mark.parametrize("age,expected", [("dark", None), ("feudal", "scouts"), ("castle", "knights"), ("imperial", "knights")])
def test_counter_opens_with_the_age(age, expected):
    coach = configured("arabia", "britons", "medium")
    coach.age.value = age
    assert coach.counter(COUNTERS["Elite Skirmisher"]) == expected


def test_learns_three_tcs_and_warns_when_one_stops(coach):
    castle = dict(age="castle", pop=(60, 80), food_vills=30)
    assert run(coach, 10, tc_working=1, **castle) == []
    assert run(coach, 2, start=11, tc_working=3, **castle) == []  # too short to count
    assert run(coach, 10, start=14, tc_working=1, **castle) == [] and coach.tcs == 1
    assert run(coach, 5, start=25, tc_working=3, **castle) == [] and coach.tcs == 3
    assert run(coach, 3, start=31, tc_working=2, **castle) == ["villager"]
    assert run(coach, 3, start=35, tc_working=2, **(castle | dict(age=None, advancing=True))) == []
    assert run(coach, 3, start=39, tc_working=2, wood_vills=60, **(castle | dict(food_vills=60))) == []


def three_tcs(coach):
    castle = dict(age="castle", food_vills=30)
    run(coach, 10, tc_working=3, pop=(60, 80), **castle)
    assert coach.tcs == 3
    return castle


def test_a_lost_tc_is_no_longer_missed(coach):
    castle = three_tcs(coach)
    for i in range(120):  # the TC and its 5 population room disappear together
        assert coach.update(reading(tc_working=2, pop=(60, 75), **castle), 10.5 + i * 0.5) == []
    assert coach.tcs == 2 and coach.extra_tcs_built == 2  # it does not start saving wood for a new one
    assert run(coach, 3, start=71, tc_working=1, pop=(60, 75), **castle) == ["villager"]
    assert run(coach, 5, start=75, tc_working=3, pop=(60, 80), **castle) == [] and coach.tcs == 3  # rebuilt


def test_a_lost_house_is_not_a_lost_tc(coach):
    castle = three_tcs(coach)
    run(coach, 5, start=10.5, tc_working=3, pop=(60, 75), **castle)
    assert run(coach, 3, start=16, tc_working=2, pop=(60, 75), **castle) == ["villager"] and coach.tcs == 3


def test_a_short_misread_of_the_room_is_not_a_lost_tc(coach):
    castle = three_tcs(coach)
    run(coach, 0.5, start=10.5, tc_working=2, pop=(60, 75), **castle)
    assert run(coach, 3, start=11.5, tc_working=2, pop=(60, 80), **castle) == ["villager"] and coach.tcs == 3


def test_the_last_tc_is_never_forgotten(coach):
    run(coach, 5, age="castle", pop=(60, 80), food_vills=30)
    assert run(coach, 5, start=6, age="castle", pop=(60, 75), food_vills=30, tc_item=None) == ["villager"]
    assert coach.tcs == 1


def test_unknown_icon_counts_as_tc_only_in_dark(coach):
    assert run(coach, 10, tc_item="unknown") == []
    assert run(coach, 10, start=11, tc_item="unknown", age="feudal") == ["villager"]


def test_menu_is_silent_and_resets(coach):
    run(coach, 2, age="imperial", pop=(10, 60), food_vills=45)
    for i in range(130):
        assert coach.update(Reading(), 2.5 + i * 0.5) == []
    assert coach.age.value is None


def test_profile_cycles(coach):
    seen = [coach.next_profile() for _ in CONFIG["profiles"]]
    assert set(seen) == set(CONFIG["profiles"]) and seen[-1] == "arabia_scouts"


def test_parsing():
    assert parse_pop("19/25") == (19, 25)
    assert parse_pop("1O / 15") == (10, 15)
    assert parse_pop("1925") is None
    assert parse_number("1,250") == 1250
    assert parse_number("") is None


def test_audio_cooldown_and_priority():
    now, played = [0.0], []
    gate, started = threading.Event(), threading.Event()

    def play(name, language):
        played.append(name)
        started.set()
        gate.wait(5)

    audio = AudioManager({"farm": 30, "house": 10, "villager": 5}, play=play, clock=lambda: now[0])
    audio.say("active")
    assert started.wait(5)
    assert audio.alarm("farm") and audio.alarm("villager") and audio.alarm("house")
    assert not audio.alarm("house")
    gate.set()
    audio.items.join()
    assert played == ["active", "house", "villager", "farm"]
    now[0] = 10
    assert audio.alarm("house") and not audio.alarm("farm")


def test_short_alt_tab_keeps_match(coach):
    run(coach, 2, age="feudal")
    match = coach.match_id
    for i in range(60):
        coach.update(Reading(), 2.5 + i * 0.5)
    assert coach.age.value == "feudal" and coach.match_id == match


def test_reminders_fire_once_after_age_up(coach):
    run(coach, 2, start=-3)
    run(coach, 3.5, start=-0.5, age="feudal")  # 8 readings, confirmed at 3.0
    assert coach.due_reminders(7.5) == []
    assert coach.due_reminders(20.0) == ["build_stable"]
    assert coach.due_reminders(93.0) == []


def test_no_reminder_when_started_mid_game(coach):
    run(coach, 5, age="castle")
    assert coach.due_reminders(100) == []


def test_back_to_dark_is_a_new_match(coach):
    run(coach, 2)
    run(coach, 5, start=2.5, age="feudal")
    match = coach.match_id
    run(coach, 5, start=8, age="dark")
    assert coach.match_id == match + 1 and coach.age.value == "dark"


def test_report(coach, tmp_path):
    report, now = MatchReport(1.7), 0.0

    def play(seconds, **kw):
        nonlocal now
        for _ in range(int(seconds * 2)):
            r = reading(**kw)
            report.update(coach, r, coach.update(r, now), now)
            now += 0.5

    play(100, wood=100)
    play(10, tc_item=None)
    play(20, pop=(25, 25))
    play(5, tc_item="unknown", age=None, advancing=True, pop=(20, 25))
    play(60, age="feudal", wood=300)
    row = report.row("x")
    assert row["tc_idle_dark_sec"] == pytest.approx(17, abs=2)
    assert row["housed_sec"] == pytest.approx(34, abs=2)
    assert row["feudal_click"] in ("3:40", "3:41", "3:42") and row["feudal_pop"] in (20, 25)
    assert row["castle_click"] == "" and row["avg_wood_feudal"] == pytest.approx(300, abs=5)
    report.save("x", tmp_path)
    report.save("x", tmp_path)
    assert len((tmp_path / "matches.csv").read_text(encoding="utf-8-sig").splitlines()) == 3


def test_report_skips_short_match(coach, tmp_path):
    report = MatchReport(1.7)
    assert report.save("x", tmp_path) is None


class FakeSource:
    def __init__(self, images):
        self.images = images

    def grab(self, roi):
        return self.images[roi].copy()


def text_image(text, h=34):
    img = np.full((h, 24 * len(text) + 20, 3), 35, np.uint8)
    cv2.putText(img, text, (8, h - 9), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (240, 240, 240), 2, cv2.LINE_AA)
    return img


def queue_image(*icons):
    """A queue with a real frame (cut from the game) and any icons."""
    slot = cv2.imread(str(ROOT / "tests/data/topbar_dark.png"))[106:184, :75]
    img = np.zeros((78, 600, 3), np.uint8)
    for i, icon in enumerate(icons):
        img[:, i * 75:(i + 1) * 75] = slot
        img[14:50, i * 75 + 18:i * 75 + 58] = icon
    return img


@pytest.mark.skipif(not (Path(__file__).parent.parent / "tests/data").exists(), reason="needs screenshots from the game")
def test_vision_reads_synthetic_screen():
    rng = np.random.default_rng(1)
    icons = {n: [rng.integers(0, 255, (36, 40, 3), np.uint8)] for n in ("villager", "loom")}
    images = {"pop_box": text_image("19/25"), "wood_box": text_image("347"),
              "food_vills_box": text_image("12"), "idle_vill_box": text_image("3"),
              "queue_box": queue_image(icons["loom"][0]), "age_box": text_image("Feudal Age"),
              "age_bar": np.full((24, 5, 3), 120, np.uint8),
              "food_box": text_image("520"), "gold_box": text_image("100"),
              "wood_vills_box": text_image("6"), "gold_vills_box": text_image("2"),
              "stone_vills_box": text_image("4"), "stone_box": text_image("650"),
              "villagers_box": text_image("15")}
    vision = Vision(FakeSource(images), {n: n for n in images}, 0.85, icons)
    assert vision.read() == Reading((19, 25), 347, 12, 3, "loom", "feudal", False, 520, 100, 6, 2, 4, 15, 1, 0, ("loom",), 650)
    images["age_bar"][:] = (0, 0, 150)  # advancing: the text is the next age
    r = vision.read()
    assert r.advancing and r.age is None
    images["age_bar"][:] = 120
    images["queue_box"] = queue_image()
    images["pop_box"] = text_image("20/25")
    r = vision.read(check_age=False)
    assert (r.pop, r.tc_item, r.age) == ((20, 25), None, None)


def test_all_civs_can_be_chosen_with_the_name_in_the_game():
    names = civ_names(CONFIG)
    assert len(names) == 57 and {names["maya"], names["inca"], names["hindustanis"]} == {"mayans", "incas", "indians"}
    for key, civ in CONFIG["civs"].items():
        assert key == "standard" or "label" in civ and civ.get("style", "archers") in CONFIG["styles"], key
        assert set(civ.get("free", [])) <= set(CONFIG["upgrades"]), key
        assert set(civ["missing_units"]).isdisjoint(civ["unit_ages"]), key


def test_free_upgrades_are_never_mentioned():
    for civ in ("franks", "vikings", "burmese", "magyars", "tatars"):
        coach = configured("arabia", civ, "medium")
        run(coach, 2)
        coach.tcs_placed = 2
        said = upgrades(coach, "castle", 3, 700, villagers=30, gold=700)
        assert said and not set(CONFIG["civs"][civ]["free"]) & set(said), civ


def test_castle_price_per_civ():
    for civ, age, price in (("britons", "castle", 650), ("franks", "castle", 553), ("franks", "imperial", 488)):
        coach = configured("arabia", civ, "medium")
        coach.age.value = age
        for stone in (700, 700 - price, 700 - price):
            coach._read_stone(stone)
        assert coach.castle_built, civ


def test_infantry_civ_khitans_and_khmer():
    goths = configured("arabia", "goths", "medium")
    goths.age.value = "feudal"
    assert goths.profile_key == "arabia_scouts" and goths._war_orders() == [["forging", "scale_mail"]]
    farm = dict(age="feudal", wood=400, food_vills=3, food=100)
    for civ, expected in (("khitans", "pasture"), ("britons", "farm")):
        coach = configured("arabia", civ, "medium")
        run(coach, 2)
        assert expected in run(coach, 5, start=3, **farm)
    rich = dict(age="castle", food=1500, gold=1500, wood=1000)
    for civ, expected in (("khmer", False), ("britons", True)):
        coach = configured("arabia", civ, "medium")
        run(coach, 2)
        coach.tcs_placed = 2
        run(coach, 5, start=3, **rich)
        assert ("imperial_buildings" in coach.due_reminders(20)) is expected


def boar_calls(coach, loom_at=None):
    """What is said when pop rises by one every 17 seconds from 4?"""
    said = []
    for t in range(0, 300):
        pop = 4 + t // 17
        coach.update(reading(age="dark", pop=(pop, 30), food_vills=min(pop - 1, 7),
                             tc_item="loom" if loom_at and pop == loom_at else "villager"), float(t))
        said += [(n, pop) for n in coach.due_reminders(float(t)) if n in ("boar", "boar_two", "loom")]
    return said


def test_boar_and_loom():
    assert boar_calls(configured("arabia", "britons", "medium")) == [("boar", 10), ("loom", 13), ("boar_two", 14)]
    assert boar_calls(configured("arena", "teutons", "medium"), loom_at=12) == [("boar", 10), ("boar_two", 14)]
    for m in ("nomad", "african_clearing"):
        assert boar_calls(configured(m, "britons", "medium")) == []


def test_no_boar_when_started_late():
    coach = configured("arabia", "britons", "medium")
    for t in range(10):
        coach.update(reading(age="dark", pop=(22, 30), food_vills=12), float(t))
        assert "boar" not in coach.due_reminders(float(t))


def test_all_maps():
    maps = CONFIG["maps"]
    assert len(maps) > 150 and set(CONFIG["top_maps"]) <= set(maps)
    assert len({m["label"] for m in maps.values()}) == len(maps)
    for key, m in maps.items():
        assert configured(key, "britons", "medium").profile_key in CONFIG["profiles"], key
    for key, start in (("black_forest", "castle"), ("team_islands", "castle"), ("arabian_desert", "feudal"), ("runestones", "feudal")):
        assert configured(key, "britons", "aggressive").profile["army"]["from"] == start, key


def test_islands_get_a_dock_but_no_walls():
    coach = configured("islands", "britons", "defensive")
    run(coach, 2)
    run(coach, 6, start=2.5, age=None, advancing=True)
    said = coach.due_reminders(60)
    assert "build_dock" in said and "wall" not in said


def test_maps_that_may_start_without_a_tc_are_quiet_until_it_is_seen():
    waiting = dict(pop=(4, 5), villagers=4, tc_item=None, tc_working=0)
    for m, quiet in (("megarandom", True), ("other", True), ("nomad", True), ("arabia", False)):
        coach = configured(m, "britons", "medium")
        assert ("house" not in run(coach, 5, **waiting)) is quiet, m


def test_game_speed_is_chosen_in_the_start_window(tmp_path, monkeypatch):
    import setup_window
    monkeypatch.setattr(setup_window, "SAVED", tmp_path / "x.json")
    monkeypatch.setitem(CONFIG["settings"], "game_speed", 1.7)  # restored after the test
    (tmp_path / "x.json").write_text('{"speed": "1.5"}', encoding="utf-8")
    setup = setup_window.load_last(CONFIG)
    assert setup.pop("speed") == "1.5" and setup.pop("language") == "en"
    for speed in ("1.5", "1.7"):
        coach = Coach(CONFIG, CONFIG["settings"]["start_profile"])
        coach.configure(**setup, speed=speed)
        assert CONFIG["settings"]["game_speed"] == float(speed)  # the report reads the same setting
    assert {k for k, _ in setup_window.options(CONFIG)["speed"]} == {"1.5", "1.7"}


def test_languages_are_complete():
    import generate_sounds
    import setup_window
    sounds = generate_sounds.wanted()
    danish = {n for code, n in sounds if code == "da"}
    for code, language in setup_window.LANGUAGES.items():
        assert danish <= {n for c, n in sounds if c in (code, "en")}, code
        assert set(language["ui"]) == set(setup_window.LANGUAGES["da"]["ui"]), code
        assert all(language["ui"].values()) and all(language["phrases"].values()), code
        assert {k for k, _ in setup_window.options(CONFIG, code)["strategy"]} == set(CONFIG["strategies"])


@pytest.mark.skipif(not (Path(__file__).parent.parent / "sounds").exists(), reason="run generate_sounds.py first")
def test_names_fall_back_to_english():
    from audio import sound_file
    assert sound_file("ballistics", "tr").parent.name == "en"
    assert sound_file("house", "tr").parent.name == "tr"


def castle_calls(civ, stone, age="castle", strategy="aggressive"):
    coach = configured("arabia", civ, strategy)
    run(coach, 2)
    said = 0
    for t in range(3, 400):
        coach.update(reading(age=age, pop=(70, 95), villagers=60, stone=stone), float(t))
        said += coach.due_reminders(float(t)).count("castle_ready")
    return said


def test_enough_stone_for_a_castle_is_said_for_every_strategy():
    assert castle_calls("britons", 649) == 0
    assert [castle_calls("britons", 650, strategy=s) for s in ("aggressive", "medium", "defensive")] == [3, 3, 3]
    assert castle_calls("britons", 650, age="feudal") == 0
    assert castle_calls("franks", 553) == castle_calls("incas", 553) == 3
    assert castle_calls("franks", 490, age="imperial") == 3 and castle_calls("franks", 490) == 0


def test_enough_stone_is_said_again_for_the_next_castle():
    coach = configured("arabia", "britons", "medium")
    run(coach, 2)
    said = []
    for t in range(3, 120):
        stone = 660 if t < 40 or t > 80 else 10
        coach.update(reading(age="castle", pop=(70, 95), villagers=60, stone=stone), float(t))
        said += [t for n in coach.due_reminders(float(t)) if n == "castle_ready"]
    assert len(said) == 2 and said[0] < 40 and said[1] > 80


@pytest.mark.parametrize("name, age, enough", [("wheelbarrow", "feudal", 30), ("wheelbarrow", "castle", 30),
                                               ("hand_cart", "castle", 55)])
def test_tc_upgrades_wait_for_villagers(name, age, enough):
    for civ, strategy in (("britons", "aggressive"), ("teutons", "medium"), ("franks", "defensive")):
        for count in (enough - 1, enough):
            coach = configured("arabia", civ, strategy)
            run(coach, 2)
            coach.tcs_placed = 2
            assert (name in upgrades(coach, age, 3, villagers=count, food_vills=10)) is (count == enough)


def age_up_plan(target, civ="britons", strategy="aggressive", m="arabia", seconds=140, **kw):
    """[(seconds after the click, sounds)] for a whole age-up."""
    before = {"feudal": "dark", "castle": "feudal", "imperial": "castle"}[target]
    coach = configured(m, civ, strategy)
    base = dict(pop=(30, 45), food_vills=12, wood_vills=9, gold_vills=7, villagers=28) | kw
    run(coach, 5, age=before, **base)
    said = []
    for i in range(int(seconds * 2)):
        coach.update(reading(**(base | dict(age=None, advancing=True))), 6 + i / 2)
        plan = coach.due_plan(6 + i / 2)
        said += [(i / 2, plan)] if plan else []
    return said


@pytest.mark.parametrize("target, seconds", [("feudal", 130), ("castle", 160), ("imperial", 190)])
def test_every_age_up_gets_a_split_a_plan_and_a_war_cry(target, seconds):
    (early, first), (late, plan) = age_up_plan(target)
    assert early == 3 and "plan_split" in first
    assert late == pytest.approx(0.8 * seconds / configured("arabia", "britons", "aggressive").settings["game_speed"], abs=1)
    assert plan[:2] == [f"plan_{target}", "plan_aggressive"] and plan[-1] == f"war_cry_{target}"
    assert "build_range" in plan and "plan_split" in plan


def test_plan_follows_strategy_and_civ():
    plans = {k: age_up_plan(*k)[1][1] for k in (("feudal", "britons", "aggressive"), ("feudal", "teutons", "aggressive"),
                                                ("feudal", "britons", "defensive"), ("castle", "britons", "aggressive"),
                                                ("castle", "britons", "medium"))}
    aggressive, stable, defensive, castle, medium = plans.values()
    assert "harass" in aggressive and "build_stable" in stable and "build_range" not in stable
    assert "close_wall" in defensive and not {"harass", "build_range"} & set(defensive)
    assert "vills_stone" in medium and "vills_stone" not in castle  # aggressive waits until Imperial
    assert castle.index("extra_tc") < castle.index("build_range") < castle.index("imperial_buildings")
    assert "close_wall" not in age_up_plan("feudal", "britons", "defensive", "arena")[1][1]


def test_split_is_scaled_to_the_villagers_you_have():
    split = [s for s in age_up_plan("feudal")[1][1] if s.split("_")[-1].isdigit()]
    assert split == ["food_12", "wood_9", "gold_7"]
    many = age_up_plan("imperial", food_vills=50, wood_vills=30, gold_vills=30, villagers=110)[1][1]
    assert {"food_50", "wood_30", "gold_35"} <= set(many)


def test_malay_age_up_is_faster_and_cancel_is_silent():
    assert age_up_plan("feudal", civ="malay")[1][0] < 45
    coach = configured("arabia", "britons", "medium")
    run(coach, 5)
    run(coach, 1, start=6, age=None, advancing=True)
    run(coach, 30, start=8)
    assert coach.age_up is None and coach.due_plan(39) == []


def test_plan_is_said_on_arrival_if_the_time_was_wrong():
    coach = configured("arabia", "britons", "medium")
    run(coach, 5)
    run(coach, 10, start=6, age=None, advancing=True)
    assert coach.due_plan(16)
    run(coach, 6, start=17, age="feudal")
    assert coach.due_plan(23)[0] == "plan_feudal" and coach.due_plan(24) == []


def test_every_plan_has_sounds():
    names = {n for code, n in generate_sounds.wanted() if code == "en"}
    for civ in CONFIG["civs"]:
        for strategy in CONFIG["strategies"]:
            for target in ("feudal", "castle", "imperial"):
                coach = configured("arabia", civ, strategy)
                coach.age.value = target
                assert set(coach._age_plan(target)) <= names, (civ, strategy, target)


def test_nothing_interrupts_the_plan():
    played, gate = [], threading.Event()
    def play(name, language):
        gate.wait(2)
        played.append(name)
    audio = AudioManager({"house": 0, "protect": 0}, play=play)
    audio.plan_gap = 0
    audio.plan(["a", "b", "c"])
    time.sleep(0.1)
    assert not audio.alarm("protect") and not audio.alarm("house")
    audio.remind("boar")
    audio.say("farm_on")
    gate.set()
    audio.items.join()
    assert played == ["a", "b", "c", "farm_on", "boar"]
    assert audio.alarm("house")  # can be said again right away


def test_plan_key_reads_the_plan_and_stops_it_again():
    played = []
    audio = AudioManager({}, play=lambda name, language: (played.append(name), time.sleep(0.1)))
    audio.plan_gap = 0
    audio.toggle_plan(["a", "b", "c", "d"])
    time.sleep(0.15)
    audio.toggle_plan(["x"])
    audio.items.join()
    assert 1 <= len(played) < 4 and "x" not in played
    audio.toggle_plan(["y"])
    audio.items.join()
    assert played[-1] == "y"


def test_next_plan_follows_the_age():
    coach = configured("arabia", "britons", "medium")
    assert coach.next_plan()[0] == "plan_feudal"  # before the match too
    for age, expected in (("dark", "feudal"), ("feudal", "castle"), ("castle", "imperial"), ("imperial", "imperial")):
        coach.age.value = age
        assert coach.next_plan()[0] == f"plan_{expected}"
    coach = configured("arabia", "britons", "medium")
    run(coach, 5)
    run(coach, 10, start=6, age=None, advancing=True)
    assert coach.next_plan()[0] == "plan_feudal"
    run(coach, 100, start=17, age=None, advancing=True)
    assert coach.due_plan(117) == []  # has already been heard


def test_a_pause_during_the_age_up_does_not_repeat_the_plan():
    coach = configured("arabia", "britons", "medium")
    run(coach, 5)
    said = []
    for t in [*range(6, 50), *range(150, 220)]:  # a 100 second pause
        coach.update(reading(age=None, advancing=True), float(t))
        said += coach.due_plan(float(t))[:1]
    assert said == ["plan_split", "plan_feudal"]


def test_villager_queued_behind_the_age_up_is_not_a_second_tc():
    """From a real match: the queued villager was read as in progress while advancing to Feudal."""
    coach = configured("arabia", "britons", "aggressive")
    run(coach, 5)
    run(coach, 60, start=6, age=None, advancing=True, tc_item="villager", tc_working=1)
    assert coach.tcs == 1
    assert "extra_tc" in age_up_plan("castle", tc_item="villager", tc_working=1)[1][1]


def ended_at(*parts):
    """When does the coach stop? parts is (seconds, state of the window, is the top bar readable)."""
    end, now = MatchEnd(**CONFIG["settings"]["match_end"]), 0.0
    for seconds, state, in_match in parts:
        for _ in range(int(seconds * 2)):
            if end.update(state, in_match, now):
                return now
            now += 0.5
    return None


def test_coach_stops_when_the_match_is_over():
    match = (600, "front", True)
    assert ended_at(match, (100, "front", False)) == pytest.approx(645, abs=1)
    assert ended_at(match, (1, "closed", False)) == pytest.approx(600, abs=1)
    assert ended_at(match, (600, "back", False), match) is None  # switched away in the middle of the match
    assert ended_at(match, (30, "front", False), match, (30, "front", False)) is None  # e.g. the tech tree
    assert ended_at((900, "front", False)) is None  # waiting in the lobby, no match yet


def test_game_window_sees_when_the_game_is_closed():
    import subprocess
    from game_window import QUERY_LIMITED, SYNCHRONIZE, kernel32
    process = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    window = GameWindow("findes_ikke")
    assert window.state() == "back"
    window.pid, window.handle = process.pid, kernel32.OpenProcess(SYNCHRONIZE | QUERY_LIMITED, False, process.pid)
    assert window.state() != "closed"
    process.communicate(b"\n")
    assert window.state() == "closed"


def test_last_words_replace_the_queue():
    played = []
    audio = AudioManager({}, play=lambda name, language: (played.append(name), time.sleep(0.2)))
    audio.plan(["a", "b", "c"])
    time.sleep(0.05)
    audio.finish("match_over")
    assert played == ["a", "match_over"]


def buy(coach, start, prices, wood=600, **kw):
    """Buy one thing every 3 seconds and return the time afterwards."""
    for price in (0, *prices):
        wood -= price
        run(coach, 2.5, start=start, wood=wood, **kw)
        start += 3
    return start


@pytest.mark.parametrize("prices, missing", [((), 2), ((25, 60, 60), 2), ((100,), 1), ((100, 100), 0), ((100, 175), 0)])
def test_two_dark_age_buildings_are_needed_for_feudal(prices, missing):
    coach = configured("arabia", "britons", "medium")
    run(coach, 5)
    now = buy(coach, 6, prices, pop=(15, 25))
    assert coach._missing_buildings("dark") == missing
    assert ("feudal_buildings" in coach.due_reminders(now)) is bool(missing)
    assert "feudal_buildings" not in coach.due_reminders(now + 1)
    rich = run(coach, 30, start=now, pop=(24, 30), food=600, wood=100)
    assert ("feudal_buildings" in rich) is bool(missing) and ("click_up" in rich) is not bool(missing)


@pytest.mark.parametrize("prices, kw, missing", [
    ((175,), {}, 2), ((175, 175), {}, 1), ((175, 175, 150), {}, 0), ((150,), dict(units=("archers",)), 0),
    ((), dict(units=("spearmen",)), 2), ((), dict(units=("archers",), techs=("fletching",)), 0)])
def test_two_feudal_buildings_are_needed_for_castle(prices, kw, missing):
    coach = configured("arabia", "britons", "medium")
    run(coach, 2)
    run(coach, 5, start=2.5, age="feudal")
    now = buy(coach, 8, prices, age="feudal", pop=(30, 45), food=300, **kw)
    assert coach._missing_buildings("feudal") == missing
    assert "castle_buildings" not in coach.due_reminders(now)
    run(coach, 2, start=now, age="feudal", pop=(30, 45), food=500, wood=600 - sum(prices), **kw)
    assert "castle_buildings" not in coach.due_reminders(coach.age_reached["feudal"] + 40)  # the plan has just said it
    assert ("castle_buildings" in coach.due_reminders(now + 60)) is bool(missing)


def test_barracks_from_dark_age_does_not_hide_the_range():
    coach = configured("arabia", "britons", "medium")
    run(coach, 5)
    now = buy(coach, 6, (175,), pop=(20, 25))
    run(coach, 5, start=now, age="feudal", wood=425)
    buy(coach, now + 6, (175, 150), wood=425, age="feudal")
    assert coach._missing_buildings("feudal") == 0


def test_plan_has_the_buildings_the_next_age_needs():
    counts = {"build_range", "build_stable", "build_blacksmith", "build_market"}
    for civ in CONFIG["civs"]:
        for strategy in CONFIG["strategies"]:
            for m in ("arabia", "arena", "nomad"):
                plan = {a: age_plan(m, civ, strategy, a) for a in ("feudal", "castle", "imperial")}
                free = CONFIG["civs"][civ].get("free_ages", False)
                assert free or len(counts & set(plan["feudal"])) >= 2, (civ, strategy, m)
                assert [("needed_next" in p) for p in plan.values()] == [not free, not free, False]


def age_plan(m, civ, strategy, age):
    coach = configured(m, civ, strategy)
    coach.age.value = age
    return coach._age_plan(age)


@pytest.mark.parametrize("age, strategy", [("feudal", "aggressive"), ("castle", "aggressive"), ("castle", "medium")])
@pytest.mark.parametrize("civ", ["britons", "teutons", "goths"])
def test_smithy_waits_for_the_click(age, strategy, civ):
    def said(age=age, **kw):
        coach = configured("arabia", civ, strategy)
        run(coach, 2)
        coach.tcs_placed = 2
        return set(upgrades(coach, age, 3, pop=(75, 100), villagers=60, gold=700, **kw))
    assert not said() & SMITHY
    assert said(advancing=True) & SMITHY
    assert said("imperial") & SMITHY  # there is no next age to save for


def test_every_hotkey_is_explained_in_the_start_window():
    import re
    import setup_window
    source = (Path(__file__).parent.parent / "main.py").read_text(encoding="utf-8")
    used = {key.upper() for key in re.findall(r'\("(f\d+)", "', source)}
    assert used == set(setup_window.KEYS)
    assert all(ui["ui"][key] for ui in setup_window.LANGUAGES.values() for key in ("keys", *used))


def test_the_sound_list_explains_the_alarms_in_every_language():
    import setup_window
    from audio import PRIORITY
    keys = [list(ui["info"]) for ui in setup_window.LANGUAGES.values()]
    assert all(k == keys[0] for k in keys)
    # These are covered by a shared line: counter units, food/gold, sell wood and pastures
    alike = {n for n in PRIORITY if n.startswith("counter_")} | {"spend_food", "spend_gold", "sell_wood", "pasture"}
    assert set(PRIORITY) - alike <= set(keys[0])
    for language in setup_window.LANGUAGES:
        rows = setup_window.explained(language)
        assert len(rows) == len(keys[0]) and all(said and meaning for _, said, meaning in rows)


def test_start_window_has_the_coach_icon():
    """The window cannot open without these files, so they must be in the project."""
    import setup_window
    from PIL import Image
    with Image.open(setup_window.ASSETS / "coach.ico") as icon:
        assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= icon.info["sizes"]
    with Image.open(setup_window.ASSETS / "coach.png") as medal:
        assert medal.mode == "RGBA" and medal.getpixel((0, 0))[3] == 0  # see-through corners


def test_start_window_opens_and_returns_the_choice(monkeypatch, tmp_path):
    import tkinter as tk
    import setup_window
    monkeypatch.setattr(setup_window, "SAVED", tmp_path / "x.json")

    def press_enter(root, _n=0):
        root.update()
        assert root.winfo_height() <= 744  # it must still fit on a small or scaled screen
        root.event_generate("<Return>")
    monkeypatch.setattr(tk.Misc, "mainloop", press_enter)
    monkeypatch.setattr(tk.Tk, "mainloop", press_enter, raising=False)
    chosen = setup_window.ask(CONFIG)
    assert chosen == {"map": "arabia", "civ": "auto", "strategy": "medium", "speed": "1.7", "language": "en"}
    assert setup_window.load_last(CONFIG) == chosen


def test_danish_has_no_turkish_words_or_voice():
    from generate_sounds import wanted
    danish = {name: sound for (code, name), sound in wanted().items() if code == "da"}
    assert danish["villager"][0] == "Lav bønder"
    assert {voice for _, voice, _ in danish.values()} == {"da-DK-JeppeNeural"}
    assert not [text for text, *_ in danish.values() if set(text) & set("çğışöüÇĞİŞÖÜ")]
