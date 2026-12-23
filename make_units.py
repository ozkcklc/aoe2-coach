"""Set-up script: create templates/units/ from the game's unit icons, with the player colour applied."""
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from make_icons import OFFSET, SLOT, game_folder
from vision import ICON_BOX, UNIT_DIR

# Type -> units, as named in the game's tech tree
TYPES = {
    "archers": ["Archer", "Crossbowman", "Arbalester", "Longbowman", "Elite Longbowman", "Plumed Archer",
                "Elite Plumed Archer"],
    "skirmishers": ["Skirmisher", "Elite Skirmisher"],
    "cav_archers": ["Cavalry Archer", "Heavy Cavalry Archer", "Kipchak", "Elite Kipchak"],
    "scouts": ["Scout Cavalry", "Light Cavalry", "Hussar", "Winged Hussar"],
    "knights": ["Knight", "Cavalier", "Paladin", "Leitis", "Elite Leitis", "Cataphract", "Elite Cataphract",
                "Steppe Lancer", "Elite Steppe Lancer"],
    "camels": ["Camel Rider", "Heavy Camel Rider"],
    "infantry": ["Militia", "Man-at-Arms", "Long Swordsman", "Two-Handed Swordsman", "Champion",
                 "Teutonic Knight", "Elite Teutonic Knight"],
    "spearmen": ["Spearman", "Pikeman", "Halberdier"],
    "eagles": ["Eagle Scout", "Eagle Warrior", "Elite Eagle Warrior"],
}
# The civs' unique units. They get the same blacksmith upgrades as the type. The Elite version is included if it exists.
OWN = {
    "archers": ["Chu Ko Nu", "Composite Bowman", "Genoese Crossbowman", "Rattan Archer", "Fire Archer",
        "Blackwood Archer"],
    "skirmishers": ["Imperial Skirmisher"],
    "cav_archers": ["Mangudai", "Camel Archer", "War Wagon", "Arambai", "Mounted Crossbowman",
        "Heavy Mounted Crossbowman", "Xianbei Raider", "Elephant Archer", "Genitour", "Bolas Rider"],
    "knights": ["Battle Elephant", "Savar", "Boyar", "Konnik", "Keshik", "Tarkan", "Coustillier",
        "Magyar Huszar", "Monaspa", "Centurion", "War Elephant", "Hei Guang Cavalry", "Iron Pagoda",
        "Tiger Cavalry", "Shrivamsha Rider", "Jarl", "Kona", "Heavy Hei Guang Cavalry"],
    "camels": ["Imperial Camel Rider", "Camel Scout", "Mameluke"],
    "infantry": ["Champi Warrior", "Condottiero", "Huskarl", "Ibirapema Warrior", "Varangian Guard",
        "Flemish Militia", "Jian Swordsman", "Legionary", "Temple Guard", "Serjeant", "Berserk",
        "Woad Raider", "Throwing Axeman", "Samurai", "Jaguar Warrior", "Shotel Warrior",
        "Karambit Warrior", "Gbeto", "Ghulam", "Obuch", "Urumi Swordsman", "White Feather Guard",
        "Liao Dao", "Guecha Warrior", "Hearth Troop", "Jomsviking", "Kamayuk", "Chakram Thrower",
        "Fire Lancer"],
}
# Only the red channel is compared: blue and green have none, cyan a little, yellow some, red and orange a lot
PLAYER_RED = {"a": 0, "b": 220, "c": 70, "d": 140}


def nodes(tree):
    if isinstance(tree, dict):
        if tree.get("Name") and "Picture Index" in tree:
            yield tree
        for value in tree.values():
            yield from nodes(value)
    elif isinstance(tree, list):
        for value in tree:
            yield from nodes(value)


def main():
    game = game_folder()
    pictures = {}
    civs = json.loads((Path(__file__).parent / "civs.json").read_text(encoding="utf-8"))
    for path in sorted((game / "resources/_common/dat/CivTechTrees").glob("*.json")):
        if {"magyar": "magyars"}.get(path.stem.lower(), path.stem.lower()) not in civs:
            continue  # the ancient civs have other icons for the same names
        tree = json.loads(path.read_text(encoding="utf-8-sig"))
        for node in nodes(tree):
            if "Research" not in str(node.get("Node Type")):
                pictures.setdefault(node["Name"], node["Picture Index"])
    UNIT_DIR.mkdir(parents=True, exist_ok=True)
    left, top, width, height = ICON_BOX
    x, y = left - OFFSET[0], top - OFFSET[1]
    for kind, names in TYPES.items():
        own = [n for name in OWN.get(kind, []) for n in (name, f"Elite {name}") if name == n or n in pictures]
        for name in names + own:
            if name not in pictures:
                print("Not found:", name)
                continue
            path = next((game / "widgetui/textures/ingame/units").glob(f"{pictures[name]:03d}_*"))
            rgba = np.array(Image.open(path).convert("RGBA")).astype(np.float32)
            mask = rgba[:, :, 3:] / 255  # 0 = the player colour goes here
            for variant, red in PLAYER_RED.items():
                image = rgba[:, :, 2::-1] * mask + np.float32([0, 0, red]) * (1 - mask)
                small = cv2.resize(image, (SLOT, SLOT), interpolation=cv2.INTER_AREA)[y:y + height, x:x + width]
                file = f"{kind}-{name.lower().replace(' ', '_')}-{variant}.png"
                cv2.imencode(".png", small.round().astype(np.uint8))[1].tofile(UNIT_DIR / file)
    print(len(list(UNIT_DIR.glob("*.png"))), "icons")


if __name__ == "__main__":
    main()
