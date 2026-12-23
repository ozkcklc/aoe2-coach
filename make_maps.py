"""Set-up script: create maps.json with every map from the game's own list, which says if a map is closed, has water etc."""
import json
import re
from pathlib import Path

from make_icons import game_folder

HERE = Path(__file__).parent
SKIP = ("CtR ", "BR ", "QS ")  # other game modes with a completely different start


def main():
    resources = game_folder() / "resources"
    names = dict(re.findall(r'^(\d+)\s+"([^"]*)"', (resources / "en/strings/key-value/key-value-strings-utf8.txt")
                            .read_text(encoding="utf-8", errors="replace"), flags=re.M))
    maps = {}
    for m in json.loads((resources / "_common/dat/maps.json").read_text(encoding="utf-8"))["map_list"]:
        label = names[str(m["name_string_id"])].strip()
        if label.startswith(SKIP) or not m.get("random_map"):
            continue
        data = {"label": label}
        if m.get("nomad"):
            data["profile"] = "nomad"
        elif m.get("water"):
            data |= {"profile": "islands", "closed": True}
        elif m.get("closed"):
            data |= {"profile": "arena_fast_castle", "closed": True, "defer": ["gold_mining"]}
        if label == "MegaRandom":
            data["starts_without_tc"] = True  # some versions start without a TC
        maps[re.sub(r"\W+", "_", label.lower()).strip("_")] = data
    maps = dict(sorted(maps.items(), key=lambda kv: kv[1]["label"]))
    (HERE / "maps.json").write_text(json.dumps(maps, indent=1, ensure_ascii=False), encoding="utf-8")
    print(len(maps), "maps")


if __name__ == "__main__":
    main()
