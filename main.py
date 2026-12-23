"""AoE2 coach. Reads the screen and plays sounds. Never sends input to the game.

  python main.py                   run the coach (Ctrl+C stops it)
  python main.py --image name.png  show what is read from a screenshot
"""
import argparse
import itertools
import json
import os
import queue
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import keyboard

from audio import AudioManager
from calibrate import LAYOUT, TOP_REGION, align
from game_window import GameWindow, MatchEnd
from logic import Coach, add_civs, add_maps, civ_names
from report import MatchReport
from setup_window import ask, load_last
from vision import ECO_FIELDS, TC_ITEMS, TEMPLATE_DIR, ScreenshotSource, ScreenSource, Vision

HERE = Path(__file__).parent


def describe(coach):
    civ = coach.civ if coach.civ_known else "auto-detect"
    where = coach.maps[coach.map_key]["label"] if coach.map_key else "no map chosen"
    return f"{where} ({coach.profile['label']}), civ: {civ}, strategy: {coach.strategy['label']}, speed: {coach.settings['game_speed']}"


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--image", help="test the reading on a screenshot")
    p.add_argument("--no-setup", action="store_true", help="use the last choice without showing the start window")
    args = p.parse_args()

    config = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    add_civs(config, json.loads((HERE / "civs.json").read_text(encoding="utf-8")))
    add_maps(config, json.loads((HERE / "maps.json").read_text(encoding="utf-8")))
    settings = config["settings"]
    setup = load_last(config)
    if not args.image and not args.no_setup:
        setup = ask(config)
        if setup is None:
            sys.exit("The window was closed. The coach was not started.")
    source = ScreenshotSource(args.image) if args.image else ScreenSource(settings["monitor"])
    if source.size[1] < 1080 and source.scale != 1:
        print("Warning: the screen is lower than 1080 pixels. Small numbers may be read incorrectly.")
    if settings["auto_align"]:
        rois = align(source, TOP_REGION)
        if rois is None and not args.image:
            print("Waiting to see the game's top bar. Switch to the game ... (Ctrl+C stops)")
            try:
                while rois is None:
                    time.sleep(1)
                    rois = align(source, TOP_REGION)
            except KeyboardInterrupt:
                sys.exit("Stopped.")
            print("Found.")
        if rois:
            config["rois"] = rois
        else:
            print("The top bar was not found in the image. Using the fields from config.json.")
    missing_rois = [n for n in LAYOUT if not config["rois"].get(n, {}).get("width")]
    if missing_rois:
        sys.exit(f"Missing fields: {', '.join(missing_rois)}\n"
                 "Run: python calibrate.py rois <screenshot.png>")

    counters = {k.lower(): v for k, v in
                json.loads((HERE / "counters.json").read_text(encoding="utf-8")).items()}
    vision = Vision(source, config["rois"], settings["template_threshold"],
                    unknown_dir=None if args.image else TEMPLATE_DIR / "unknown")
    missing_icons = [i for i in TC_ITEMS if i not in vision.templates]
    if missing_icons:
        print(f"Missing icons: {', '.join(missing_icons)}")
    has_villager = "villager" in vision.templates
    if not has_villager:
        print("villager.png is missing, so the TC alarm is off.")

    if args.image:
        for key, value in asdict(vision.read()).items():
            print(f"{key:>11}: {value}")
        queue_region = source.grab(config["rois"]["queue_box"])
        for name in vision.templates:
            print(f"  match {name:<12} {vision.score(queue_region, name):.2f}")
        return

    coach = Coach(config, settings["start_profile"], tc_alarm=has_villager)
    audio = AudioManager(settings["cooldowns"])
    audio.language = setup.pop("language")
    coach.configure(**setup)
    # Hotkeys run in their own thread. Let the main loop carry them out, so state only changes in one place.
    commands = queue.SimpleQueue()
    for key, command in (("f6", "profile"), ("f7", "farm"), ("f8", "setup"), ("f9", "pause"),
                         ("f12", "plan")):
        keyboard.add_hotkey(key, commands.put, args=(command,))

    report = MatchReport(settings["game_speed"])
    report_label = coach.profile["label"]  # remembered, so a new match does not change the name of the old one
    match_id = coach.match_id
    game, match_end = GameWindow(), MatchEnd(**settings["match_end"])
    paused = False
    next_age_check = next_civ_check = next_owner_check = 0.0
    eco_fields = itertools.cycle(ECO_FIELDS)
    (HERE / "logs").mkdir(exist_ok=True)
    log_path = HERE / "logs" / f"{datetime.now():%Y-%m-%d_%H-%M-%S}.jsonl"
    print(f"The coach is running. {describe(coach)}. Log: {log_path}")
    print("F6 = profile, F7 = farm alarm on/off, F8 = new map/civ/strategy, F9 = pause, F12 = hear the plan (or stop it), Ctrl+C = stop")

    try:
        with log_path.open("w", encoding="utf-8", buffering=1) as log:
            while True:
                start = time.monotonic()
                while not commands.empty():
                    command = commands.get()
                    if command == "profile":
                        audio.say(f"profile_{coach.next_profile()}")
                        print(f"Profile: {coach.profile['label']}")
                    elif command == "setup":
                        setup = ask(config)  # new match: choose again
                        if setup:
                            audio.language = setup.pop("language")
                            coach.configure(**setup)
                            match_end = MatchEnd(**settings["match_end"])
                            next_age_check = 0.0
                            print(describe(coach))
                            audio.say(f"profile_{coach.profile_key}")
                    elif command == "plan":
                        audio.toggle_plan(coach.next_plan())
                    elif command == "farm":
                        coach.farm_enabled = not coach.farm_enabled
                        audio.say("farm_on" if coach.farm_enabled else "farm_off")
                    else:
                        paused = not paused
                        audio.stop_plan()
                        if not paused:
                            coach.reset_timers()
                            next_age_check = 0.0
                        audio.say("pause" if paused else "active")

                in_match = False
                if not paused:
                    check_age = start >= next_age_check
                    # One field per tick, so the OCR work is spread evenly
                    reading = vision.read(check_age, (next(eco_fields),))
                    if check_age and reading.pop:
                        # Quick repeats until the age is confirmed
                        settled = reading.age is not None and reading.age == coach.age.value
                        next_age_check = start + (settings["age_check_sec"] if settled else 0)
                    in_match = reading.pop is not None
                    active = coach.update(reading, start)
                    if reading.pop and not coach.civ_known and start >= next_civ_check:
                        next_civ_check = start + 1.5
                        if coach.see_civ(vision.read_civ(civ_names(config))):
                            if "label" in config["civs"][coach.civ]:  # only the civs that have a sound
                                audio.say(f"civ_{coach.civ}")
                            print(f"Civ: {coach.civ}. Profile: {coach.profile['label']}")
                    enemy = None
                    if reading.pop:
                        unit, owner = vision.read_selected(counters)
                        if coach.is_enemy(owner):
                            enemy = unit
                        elif start >= next_owner_check and (coach.needs_owner() or owner):
                            next_owner_check = start + 1.5
                            coach.see_owner(owner or vision.read_owner())
                    if coach.match_id != match_id:
                        report.save(report_label)
                        report = MatchReport(settings["game_speed"])
                        match_id = coach.match_id
                    report.update(coach, reading, active, start)
                    report_label = f"{coach.profile['label']} / {coach.civ} / {coach.strategy['label']}"
                    if enemy and coach.counter(counters[enemy]):
                        active = [f"counter_{coach.counter(counters[enemy])}", *active]
                    played = [a for a in active if audio.alarm(a)]
                    for name in (coach.due_reminders(start) + coach.due_upgrade(reading, start)
                                 + coach.expected_counter(start)) if reading.pop else []:
                        audio.remind(name)
                        played.append(name)
                    plan = coach.due_plan(start) if reading.pop else []
                    audio.plan(plan)
                    played += plan
                    if reading.pop:
                        log.write(json.dumps({
                            "time": datetime.now().isoformat(timespec="milliseconds"),
                            "profile": coach.profile_key,
                            "map": coach.map_key,
                            **asdict(reading),
                            "age": coach.age.value,
                            "tcs": coach.tcs,
                            "civ": coach.civ,
                            "strategy": coach.strategy_key,
                            "enemy": enemy,
                            "active": active,
                            "played": played,
                        }) + "\n")
                    if played:
                        print(f"{datetime.now():%H:%M:%S} pop={reading.pop} wood={reading.wood} "
                              f"food_vills={reading.food_vills} age={coach.age.value} -> {', '.join(played)}")
                state = game.state()
                if match_end.update("back" if paused and state == "front" else state, in_match, start):
                    print("The match is over. The coach is stopping.")
                    audio.finish("match_over")
                    break
                time.sleep(max(0.0, settings["tick_rate_sec"] - (time.monotonic() - start)))
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        keyboard.unhook_all()
        report.save(report_label)


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)  # everything is saved; the keyboard hook can otherwise crash while Python shuts down
