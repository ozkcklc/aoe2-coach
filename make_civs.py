"""Set-up script: create civs.json with what each civ is missing, from the game's tech trees."""
import json
from pathlib import Path

from make_icons import game_folder
from make_units import nodes

HERE = Path(__file__).parent
UNITS = {"knights": "Knight", "camels": "Camel Rider", "light_cavalry": "Light Cavalry", "pikemen": "Spearman",
         "skirmishers": "Skirmisher", "archers": "Archer", "mangonels": "Mangonel", "scorpions": "Scorpion",
         "monks": "Monk", "swordsmen": "Militia", "eagles": "Eagle Scout", "scouts": "Scout Cavalry",
         "champi": "Champi Scout"}
AGES = ("dark", "feudal", "castle", "imperial")


def main():
    upgrades = json.loads((HERE / "config.json").read_text(encoding="utf-8"))["upgrades"]
    trees, ages = {}, {}
    for path in (game_folder() / "resources/_common/dat/CivTechTrees").glob("*.json"):
        found, opens = {}, {}
        for node in nodes(json.loads(path.read_text(encoding="utf-8-sig"))):
            found[node["Name"]] = found.get(node["Name"], False) or node.get("Node Status") != "NotAvailable"
            opens[node["Name"]] = AGES[min(max(node.get("Age ID", 1), 1), 4) - 1]
        if found.get("Archer") and "Fletching" in found and found.get("Monk"):  # the ancient civs have a completely different tree
            trees[path.stem.lower()], ages[path.stem.lower()] = found, opens
    everywhere = {name for found in trees.values() for name in found}
    print("Not in any tech tree:", [u["text"] for u in upgrades.values() if u["text"] not in everywhere],
          [n for n in UNITS.values() if n not in everywhere])
    civs = {}
    for civ, found in sorted(trees.items()):
        data = {"missing": [k for k, u in upgrades.items() if u["text"] in everywhere and not found.get(u["text"])],
                "missing_units": [k for k, n in UNITS.items() if n in everywhere and not found.get(n)]}
        data["unit_ages"] = {k: ages[civ][n] for k, n in UNITS.items() if found.get(n)}
        if "scouts" in data["unit_ages"]:
            data["unit_ages"]["scouts"] = "feudal"  # you start with one, but the stable only comes in Feudal
        # Upgrades the civ gets in a different age than the one in config.json
        data["upgrade_ages"] = {k: ages[civ][u["text"]] for k, u in upgrades.items()
                                if found.get(u["text"]) and ages[civ][u["text"]] != u["age"]}
        if data["upgrade_ages"]:
            print("Different age:", civ, data["upgrade_ages"])
        if "knights" in data["missing_units"]:
            data["fast_unit"] = ("eagles" if found.get("Eagle Warrior") else
                                 "champi" if found.get("Champi Scout") else "light_cavalry")
        civs["magyars" if civ == "magyar" else civ] = data
    (HERE / "civs.json").write_text(json.dumps(civs, indent=1), encoding="utf-8")
    print(len(civs), "civs. Aztecs:", civs["aztecs"])


if __name__ == "__main__":
    main()
