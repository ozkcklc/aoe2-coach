"""Set-up script: create the icons in templates/ from the game's own image files (only reads from the game)."""
import re
import sys
import winreg
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from vision import ICON_BOX, TEMPLATE_DIR

ANCHOR_SIZE = 84  # size of the wood icon in the top bar at 3840x2160
ANCHOR_CROP = (3, 2, 74, 54)  # left, top, width, height: without the frame and the number
SLOT = 75  # size of the icon on screen at 3840x2160
OFFSET = (-1, 0)  # measured against icons seen on screen; SLACK in vision.py covers the rest
ICONS = {
    "feudal_age": "030_feudal_age", "castle_age": "031_castle_age", "imperial_age": "032_imperial_age",
    "loom": "006_loom", "town_watch": "069_town_watch", "town_patrol": "089_town_patrol",
    "wheelbarrow": "079_wheelbarrow", "hand_cart": "042_hand_cart",
    "double_bit_axe": "070_double-bit_axe", "bow_saw": "071_bow_saw", "two_man_saw": "081_two-man_saw",
    "horse_collar": "002_horse_collar", "heavy_plow": "001_heavy_plow", "crop_rotation": "000_crop_rotation",
    "forging": "017_forging", "iron_casting": "018_iron_casting", "blast_furnace": "021_blast_furnace",
    "scale_barding": "066_scale_barding_armor", "chain_barding": "023_chain_barding_armor",
    "plate_barding": "065_plate_barding_armor", "fletching": "034_fletching",
    "bodkin_arrow": "035_bodkin_arrow", "bracer": "037_bracer", "padded_archer": "049_padded_archer_armor",
    "leather_archer": "050_leather_archer_armor", "ring_archer": "051_ring_archer_armor",
    "scale_mail": "063_scale_mail_armor", "chain_mail": "022_chain_mail_armor", "plate_mail": "064_plate_mail_armor",
    "bloodlines": "110_bloodlines", "husbandry": "010_husbandry", "thumb_ring": "112_thumb_ring",
    "squires": "080_squires", "crossbowman": "029_crossbowman", "arbalester": "054_arbalest",
    "elite_skirmisher": "028_elite_skirmisher", "heavy_cav_archer": "052_heavy_cav_archer",
    "light_cavalry": "043_light_cavalry", "hussar": "122_hussar", "cavalier": "078_cavalier",
    "paladin": "045_paladin", "heavy_camel": "055_heavy_camel", "man_at_arms": "085_man-at-arms",
    "long_swordsman": "048_long_swordsman", "two_handed": "053_two-handed_swordsman", "champion": "044_champion",
    "pikeman": "036_pikeman", "halberdier": "106_halberdier", "eagle_warrior": "075_eagle_warrior",
    "elite_eagle": "115_elite_eagle_warrior",
    "ballistics": "025_ballistics", "chemistry": "012_chemistry",
    "gold_mining": "015_gold_mining", "gold_shaft": "062_gold_shaft_mining",
    "stone_mining": "087_stone_mining", "stone_shaft": "088_stone_shaft_mining",
}
VILLAGER_ICON = "016_50730"  # the woman; the man is bare-chested and has no player colour
TECH_RED = {2: 70, 3: 140, 4: 220}  # name_N.png -> red in the player colour, for upgrades that show it
VILLAGER_MAN = "015_50730"
VILLAGER_RED = {2: 0, 3: 70, 4: 140, 5: 200, 6: 255}  # villager_N.png -> red in the player colour


def game_folder():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
        steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
    libraries = re.findall(r'"path"\s+"(.+?)"', (steam / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8"))
    for library in libraries:
        folder = Path(library.replace("\\\\", "\\")) / "steamapps/common/AoE2DE"
        if folder.exists():
            return folder
    sys.exit("Cannot find AoE2DE in Steam.")


def render(path):
    """The middle of the icon, as the coach cuts it out of the queue."""
    image = np.array(Image.open(path).convert("RGB"))[:, :, ::-1]
    image = cv2.resize(image, (SLOT, SLOT), interpolation=cv2.INTER_AREA)
    left, top, width, height = ICON_BOX
    x, y = left - OFFSET[0], top - OFFSET[1]
    return image[y:y + height, x:x + width]


def render_player(name, red, folder="units"):
    """A unit icon with the player colour applied. Only the red channel is compared, so the rest does not matter."""
    path = game_folder() / f"widgetui/textures/ingame/{folder}/{name}.DDS"
    rgba = np.array(Image.open(path).convert("RGBA")).astype(np.float32)
    mask = rgba[:, :, 3:] / 255  # 0 = the player colour goes here
    image = rgba[:, :, 2::-1] * mask + np.float32([0, 0, red]) * (1 - mask)
    image = cv2.resize(image, (SLOT, SLOT), interpolation=cv2.INTER_AREA)
    left, top, width, height = ICON_BOX
    x, y = left - OFFSET[0], top - OFFSET[1]
    return image[y:y + height, x:x + width].round().astype(np.uint8)


def make_anchor():
    """The logs in the wood icon of the top bar, which every field is measured from."""
    path = game_folder() / "widgetui/textures/ingame/icons/resource_wood.png"
    image = np.array(Image.open(path).convert("RGB"))[:, :, ::-1]
    image = cv2.resize(image, (ANCHOR_SIZE, ANCHOR_SIZE), interpolation=cv2.INTER_AREA)
    left, top, width, height = ANCHOR_CROP
    cv2.imencode(".png", image[top:top + height, left:left + width])[1].tofile(TEMPLATE_DIR / "anchor.png")
    print("anchor.png")


def make_tech_colors(name, file):
    for number, red in TECH_RED.items():
        cv2.imencode(".png", render_player(file, red, "tech"))[1].tofile(TEMPLATE_DIR / f"{name}_{number}.png")


def make_villagers():
    man = render_player(VILLAGER_MAN, 0)
    cv2.imencode(".png", man)[1].tofile(TEMPLATE_DIR / "villager.png")
    for number, red in VILLAGER_RED.items():
        file = TEMPLATE_DIR / f"villager_{number}.png"
        cv2.imencode(".png", render_player(VILLAGER_ICON, red))[1].tofile(file)
        print(file.name)


def main():
    folder = game_folder() / "widgetui/textures/ingame/tech"
    TEMPLATE_DIR.mkdir(exist_ok=True)
    for name, file in ICONS.items():
        cv2.imencode(".png", render(folder / f"{file}.DDS"))[1].tofile(TEMPLATE_DIR / f"{name}.png")
        print(f"{name}.png")
        alpha = np.array(Image.open(folder / f"{file}.DDS").convert("RGBA"))[:, :, 3]
        if (alpha < 128).mean() > 0.01:  # shows the player colour
            make_tech_colors(name, file)
    make_villagers()
    make_anchor()


if __name__ == "__main__":
    main()
