"""Set-up script: create the .wav files for every language in languages.json (sounds/<language>/). Needs internet and ffmpeg.

Run it again if you add a profile. Existing files are skipped.
If you changed a text or the voice, use: python generate_sounds.py --force
"""
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import edge_tts
from edge_tts.exceptions import EdgeTTSException

from logic import MAX_SPLIT

HERE = Path(__file__).parent
TRIM = "silenceremove=start_periods=1:start_threshold=-45dB"
PHRASES = {
    "villager": "Köylü",
    "farm": "Byg farm",
    "pasture": "Byg pasture",
    "house": "Byg hus",
    "two_houses": "Byg to huse",
    "idle": "Idle villager",
    "click_up": "Klik op",
    "click_castle": "Klik Castle",
    "click_imperial": "Klik Imperial",
    "vills_food": "Flere på mad",
    "vills_wood": "Flere på træ",
    "vills_gold": "Flere på guld",
    "army": "Lav hær",
    "counter_skirmishers": "Lav skirmishers",
    "counter_archers": "Lav archers",
    "counter_knights": "Lav knights",
    "counter_scouts": "Lav scouts",
    "counter_pikemen": "Lav spydmænd",
    "counter_camels": "Lav kameler",
    "counter_swordsmen": "Lav sværdmænd",
    "counter_eagles": "Lav eagles",
    "counter_champi": "Lav champi warriors",
    "counter_mangonels": "Lav mangonels",
    "counter_scorpions": "Lav scorpions",
    "counter_monks": "Lav munke",
    "counter_light_cavalry": "Lav light cavalry",
    "mix_knights": "Vent skirmishers og onagers. Bland knights i",
    "mix_eagles": "Vent skirmishers og onagers. Bland eagles i",
    "mix_champi": "Vent skirmishers og onagers. Bland champi warriors i",
    "mix_light_cavalry": "Vent skirmishers og onagers. Bland light cavalry i",
    "mix_skirmishers": "Vent spydmænd og kameler. Bland skirmishers i",
    "attack": "Angrib nu",
    "plan_feudal": "Her er planen for Feudal",
    "plan_castle": "Her er planen for Castle",
    "plan_imperial": "Her er planen for Imperial",
    "plan_aggressive": "Pres ham tidligt, og giv ham ikke ro",
    "plan_medium": "Hold økonomi og hær i balance",
    "plan_defensive": "Beskyt din økonomi, og stå fast",
    "plan_split": "Fordel bønderne sådan",
    "save_wood": "Spar træ til town centers",
    "first_upgrade": "Første upgrade",
    "war_cry_feudal": "Hvæs sværdene! Kampen begynder nu!",
    "war_cry_castle": "Løft skjoldene! Ingen kan stoppe os! Frem!",
    "war_cry_imperial": "Nu tager vi det hele! Til kamp, til sejr!",
    "match_over": "Kampen er slut. Coachen stopper",
    "feudal_buildings": "Byg mill og lumber camp, så du kan gå til Feudal",
    "castle_buildings": "Du skal have to af disse for at gå til Castle: range, stald, smedje eller market",
    "needed_next": "De skal stå, før du kan gå til næste alder",
    "build_market": "Byg market",
    "gold_to_wood": "Flyt fem bønder fra guld til træ",
    "harass": "Angrib hans bønder",
    "protect": "Beskyt dine bønder",
    "spend_food": "Brug din mad",
    "spend_wood": "Brug dit træ",
    "spend_gold": "Brug dit guld",
    "vills_stone": "Otte bønder på sten",
    "castle_ready": "Nok sten til Castle",
    "boar": "Hent boar",
    "boar_two": "Hent boar nummer to",
    "loom": "Husk Loom",
    "imperial_buildings": "Byg church og university",
    "stone_done": "Flyt bønder fra sten",
    "sell_food": "Sælg mad",
    "sell_wood": "Sælg træ",
    "buy_food": "Køb mad",
    "trade": "Lavt guld, overvej trade",
    "build_barracks": "Byg barak",
    "build_barracks_more": "Byg en barak mere",
    "build_blacksmith": "Byg smedje",
    "build_range": "Byg range",
    "build_stable": "Byg stald",
    "farm_on": "Farm alarm til",
    "farm_off": "Farm alarm fra",
    "pause": "Pause",
    "active": "Aktiv",
}
SLOW = "-20%"  # speaking rate of the plan
# "9 on food" etc.: every number up to 20, then multiples of five (as in logic.py)
SPLIT = {"food": "{n} på mad", "wood": "{n} på træ", "gold": "{n} på guld"}
COUNTS = (*range(1, 21), *range(25, MAX_SPLIT + 1, 5))
# Words with their own voice and rate
SPECIAL = {"villager": ("tr-TR-AhmetNeural", "-35%")}


def speak(text, voice, rate, path, attempts=6):
    """The service regularly drops the connection for no reason, so try again."""
    for attempt in range(1, attempts + 1):
        try:
            edge_tts.Communicate(text, voice, rate=rate).save_sync(str(path))
            return
        except EdgeTTSException:
            path.unlink(missing_ok=True)
            if attempt == attempts:
                raise
            time.sleep(attempt)


def split_texts(split):
    return {f"{name}_{n}": text.format(n=n) for name, text in split.items() for n in COUNTS}


def only_in_plan(name):
    return (name.startswith(("plan_", "war_cry_")) or name in ("save_wood", "first_upgrade", "needed_next", "build_market")
            or name.rpartition("_")[0] in SPLIT and name.rpartition("_")[2].isdigit())


def shared_with_plan(config):
    """Sounds used by both the alarms and the plan."""
    names = {"build_barracks", "build_blacksmith", "imperial_buildings", "vills_stone", "harass"}
    names |= {s["building"] for s in config["styles"].values()}
    for source in (config, *config["profiles"].values(), *config["strategies"].values()):
        names |= {r["sound"] for r in source.get("reminders", [])}
    return names | {n for ages in config["upgrade_order"].values() for order in ages.values() for n in order}


def wanted():
    """{(language, sound): (text, voice, rate)}. Danish lives here and in config.json, the others in languages.json.

    Names of upgrades, civs and profiles are English and shared by every language except Danish.
    """
    config = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    languages = json.loads((HERE / "languages.json").read_text(encoding="utf-8"))
    danish = PHRASES | split_texts(SPLIT)
    for source in (config, *config["profiles"].values(), *config["strategies"].values()):
        danish |= {r["sound"]: r["text"] for r in source.get("reminders", [])}
    names = {f"profile_{k}": p["label"] for k, p in config["profiles"].items()}
    names |= {k: u["text"] for k, u in config["upgrades"].items()}
    names |= {f"civ_{k}": v["label"] for k, v in config["civs"].items() if "label" in v}
    sounds = {("da", n): (t, *SPECIAL.get(n, (languages["da"]["voice"], "+0%"))) for n, t in (danish | names).items()}
    for code, language in languages.items():
        if code != "da":
            texts = language["phrases"] | split_texts(language["split"]) | (names if code == "en" else {})
            sounds |= {(code, n): (t, language["voice"], "+0%") for n, t in texts.items()}
    # The plan is read slowly. What it shares with the alarms gets an extra, slower version
    shared = shared_with_plan(config)
    slow = {(code, f"slow_{n}"): (t, voice, SLOW) for (code, n), (t, voice, _) in sounds.items() if n in shared}
    return {key: (t, voice, SLOW if only_in_plan(key[1]) else rate) for key, (t, voice, rate) in sounds.items()} | slow


def make(item):
    (code, name), (text, voice, rate) = item
    wav = HERE / "sounds" / code / f"{name}.wav"
    mp3 = wav.with_suffix(".mp3")
    try:
        speak(text, voice, rate, mp3)
    except EdgeTTSException:
        return f"{code}/{name}"  # do the others first and try again on the next run
    # Trim the silence at both ends so the alarm is short and starts at once
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3),
                    "-af", f"{TRIM},areverse,{TRIM},areverse",
                    "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(wav)], check=True)
    mp3.unlink()
    print(f"{code}/{name}.wav  <- {text}", flush=True)


def main():
    sys.stdout.reconfigure(errors="replace")  # not every output can show Chinese
    sounds = wanted()
    for code in {code for code, _ in sounds}:
        (HERE / "sounds" / code).mkdir(parents=True, exist_ok=True)
    todo = [item for item in sounds.items() if "--force" in sys.argv
            or not (HERE / "sounds" / item[0][0] / f"{item[0][1]}.wav").exists()]
    with ThreadPoolExecutor(6) as pool:
        failed = [f for f in pool.map(make, todo) if f]
    print(f"{len(todo) - len(failed)} created, {len(failed)} missing. Run again if any are missing.")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
