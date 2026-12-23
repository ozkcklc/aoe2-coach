"""Calibration.

  python calibrate.py shot name.png          take a screenshot in 5 seconds
  python calibrate.py auto name.png          find the fields automatically
  python calibrate.py icon name.png loom     save the first icon in the queue as loom
  python calibrate.py icon name.png loom --select   select the icon yourself
  python calibrate.py rois name.png [field]  select fields by hand if auto fails

In the window: drag a rectangle, press Enter to save or C to skip.
"""
import argparse
import json
import time
from pathlib import Path

import cv2
import mss
import mss.tools

from vision import ICON_BOX, TC_ITEMS, TEMPLATE_DIR, ImageSource

CONFIG = Path(__file__).parent / "config.json"
ANCHOR = TEMPLATE_DIR / "anchor.png"  # the wood icon, which every field is measured from
# Measured at 3840x2160: (left, top, width, height) relative to the anchor
LAYOUT = {
    "wood_box": (86, 24, 100, 38),
    "food_vills_box": (242, 56, 40, 27),
    "pop_box": (888, 24, 130, 38),
    "idle_vill_box": (1062, 42, 32, 28),
    "queue_box": (-16, 98, 1600, 78),
    "food_box": (286, 24, 100, 38),
    "gold_box": (486, 24, 100, 38),
    "stone_box": (686, 24, 100, 38),
    "wood_vills_box": (42, 56, 40, 27),
    "gold_vills_box": (442, 56, 40, 27),
    "stone_vills_box": (642, 56, 40, 27),
    "villagers_box": (828, 56, 54, 27),  # room for three digits
    "civ_box": (1260, 1823, 446, 42),  # "name (Civ)" in the bottom panel
    "unit_box": (560, 1823, 480, 42),  # name of the selected object, same line
    "age_box": (1254, 20, 340, 44),
    "age_bar": (1236, 24, 5, 24),
}


def load():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def save_config(config):
    CONFIG.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")


def find_anchor(image):
    """(left, top, similarity) of the wood icon in the upper part of the screen."""
    anchor = ImageSource(ANCHOR).image
    top = image[:max(200, image.shape[0] // 8), :image.shape[1] // 2]
    _, score, _, (left, y) = cv2.minMaxLoc(cv2.matchTemplate(top, anchor, cv2.TM_CCOEFF_NORMED))
    return left, y, score


def align(source, region):
    """Find the top bar in a region of the source. Return the fields or None."""
    left, top, score = find_anchor(source.grab(region))
    return place_rois(left, top) if score >= 0.9 else None


def place_rois(left, top):
    return {n: {"top": max(0, top + t), "left": max(0, left + l), "width": w, "height": h}
            for n, (l, t, w, h) in LAYOUT.items()}


def select(image, title):
    cv2.namedWindow(title, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(title, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
    left, top, width, height = map(int, cv2.selectROI(title, image, showCrosshair=False))
    cv2.destroyWindow(title)
    return {"top": top, "left": left, "width": width, "height": height} if width and height else None


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("shot", "auto", "rois", "icon"))
    p.add_argument("image")
    p.add_argument("name", nargs="?")
    p.add_argument("--select", action="store_true", help="select the icon yourself")
    a = p.parse_args()
    config = load()

    if a.command == "shot":
        print("Switch to the game now. Screenshot in 5 seconds ...")
        time.sleep(5)
        with mss.mss() as sct:
            shot = sct.grab(sct.monitors[config["settings"]["monitor"]])
            mss.tools.to_png(shot.rgb, shot.size, output=a.image)
        print(f"Saved: {a.image} ({shot.width}x{shot.height})")
        return

    image = ImageSource(a.image).image
    if a.command == "auto":
        left, top, score = find_anchor(image)
        if score < 0.9:
            print(f"Top bar not found (similarity {score:.2f}). Is the game visible at 3840x2160 "
                  "with the same UI scale? Otherwise use: python calibrate.py rois")
            raise SystemExit(1)
        config["rois"] = place_rois(left, top)
        save_config(config)
        print(f"The fields are saved (similarity {score:.2f}). Check with: python main.py --image {a.image}")
    elif a.command == "rois":
        if a.name and a.name not in LAYOUT:
            p.error(f"unknown field. Choose from: {', '.join(LAYOUT)}")
        for name in [a.name] if a.name else list(LAYOUT):
            print(f"Select {name} ...")
            roi = select(image, name)
            if roi:
                config["rois"][name] = roi
                config["settings"]["auto_align"] = False  # otherwise the fields are overwritten at start-up
                save_config(config)
            print(f"  {roi or 'skipped'}")
    else:
        base = a.name[:-2] if a.name and a.name[-2:-1] == "_" and a.name[-1].isdigit() else a.name
        if base not in TC_ITEMS:
            p.error(f"unknown icon. Choose from: {', '.join(TC_ITEMS)} (optionally with _2, _3 for variants)")
        if a.select:
            roi = select(image, a.name)
        else:
            box, (l, t, w, h) = config["rois"]["queue_box"], ICON_BOX
            roi = {"top": box["top"] + t, "left": box["left"] + l, "width": w, "height": h}
        if not roi:
            print("Skipped")
            return
        crop = image[roi["top"]:roi["top"] + roi["height"], roi["left"]:roi["left"] + roi["width"]]
        target = TEMPLATE_DIR / f"{a.name}.png"
        cv2.imencode(".png", crop)[1].tofile(target)
        print(f"Saved: {target}")


if __name__ == "__main__":
    main()
