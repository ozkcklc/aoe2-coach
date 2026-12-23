"""Set-up script: create counters.json (unit -> what it is weak against) from the game's own text."""
import json
import re
from pathlib import Path

from make_icons import game_folder

# The game's words -> our answers. Land units only.
WORDS = {"spearman-line": "pikemen", "pikemen": "pikemen", "skirmishers": "skirmishers", "camel riders": "camels", "cavalry": "knights",
         "units at close range": "knights", "melee units": "knights", "mangonel-line": "mangonels",
         "siege weapons": "mangonels", "scorpions": "scorpions", "monks": "monks", "militia-line": "swordsmen",
         "infantry": "swordsmen", "foot archers": "archers", "archery units": "archers", "ranged soldiers": "archers",
         "mounted archers": "archers", "ranged units": "archers", "light cavalry": "light_cavalry",
         "scout cavalry-line": "light_cavalry", "eagle warriors": "light_cavalry"}
NAVAL = re.compile(r"ship|galley|galleon|hulk|dock|dromon|caravel|carrack|lembos|tower|raft|keep", re.I)


# Not in the text, or buildings that reveal what is coming
EXTRA = {"Trebuchet": ["knights"], "Packed Trebuchet": ["knights"], "Archery Range": ["skirmishers"],
         "Stable": ["pikemen"], "Siege Workshop": ["knights"], "Monastery": ["light_cavalry"]}


def main():
    path = game_folder() / "resources/en/strings/key-value/key-value-strings-utf8.txt"
    units, unknown = {}, set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.search(r"(?:Create|Build|Train) <b>([^<]+)<b>(.*)", line)
        weak = m and re.search(r"Weak vs\.? ([^.\\]+)", m[2])
        if not weak or NAVAL.search(m[1]):
            continue
        answers = []
        for word in re.split(r",\s*(?:and |especially )?|\s+and\s+", weak[1].strip()):
            word = re.sub(r"\s+at (?:long|medium) range$", "", word.strip().lower())
            if word in WORDS:
                answers += [WORDS[word]] if WORDS[word] not in answers else []
            else:
                unknown.add((m[1], word))
        if answers:
            units.setdefault(m[1], answers)
    units |= EXTRA
    (Path(__file__).parent / "counters.json").write_text(
        json.dumps(dict(sorted(units.items())), indent=1, ensure_ascii=False), encoding="utf-8")
    print(len(units), "units. Not translated:", sorted(unknown))


if __name__ == "__main__":
    main()
