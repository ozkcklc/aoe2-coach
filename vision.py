"""Screen capture, OCR and icon recognition."""
import difflib
import re
import time
from pathlib import Path

import cv2
import mss
import numpy as np
from rapidocr_onnxruntime import RapidOCR

from logic import AGES, Reading

TEMPLATE_DIR = Path(__file__).parent / "templates"
# Everything that occupies the TC. Age-ups are seen on the red bar, because the icon follows the civilisation
ECO_TECHS = ("double_bit_axe", "bow_saw", "two_man_saw", "horse_collar", "heavy_plow", "crop_rotation",
             "gold_mining", "gold_shaft")
WAR_TECHS = ("forging", "iron_casting", "blast_furnace", "scale_barding", "chain_barding", "plate_barding",
             "fletching", "bodkin_arrow", "bracer", "padded_archer", "leather_archer", "ring_archer",
             "ballistics", "chemistry", "scale_mail", "chain_mail", "plate_mail", "bloodlines", "husbandry",
             "thumb_ring", "squires", "crossbowman", "arbalester", "elite_skirmisher", "heavy_cav_archer",
             "light_cavalry", "hussar", "cavalier", "paladin", "heavy_camel", "man_at_arms", "long_swordsman",
             "two_handed", "champion", "pikeman", "halberdier", "eagle_warrior", "elite_eagle")
OTHER_TECHS = ("stone_mining", "stone_shaft")  # only so they are not mistaken for Gold Mining and Gold Shaft
AGE_ITEMS = ("feudal_age", "castle_age", "imperial_age")  # the same for all civs: advancing to the next age
UNIT = "unit:"  # in front of the type, so e.g. the unit and the upgrade Cavalier are not mixed up
UNIT_DIR = Path(__file__).parent / "templates" / "units"
TC_ITEMS = ("villager", "loom", "wheelbarrow", "hand_cart", "town_watch",
            "town_patrol")
ECO_FIELDS = ("food", "gold", "stone", "wood_vills", "gold_vills", "stone_vills", "villagers")
STRIPS = 5
SLOT_PITCH = 75  # distance between the icons in the queue
ICON_BOX = (18, 14, 40, 36)  # the middle of the icon in a slot: without count and frame
MAX_UNKNOWN = 60
SLACK = 2  # pixels an icon may be shifted


def parse_number(text):
    digits = re.sub(r"\D", "", text.replace("O", "0").replace("o", "0"))
    return int(digits) if digits else None


def parse_pop(text):
    m = re.search(r"(\d{1,3})\s*/\s*(\d{1,3})", text.replace("O", "0").replace("o", "0"))
    if not m:
        return None
    current, maximum = int(m[1]), int(m[2])
    return (current, maximum) if 0 < maximum <= 500 else None


def parse_age(text):
    text = text.lower()
    return next((a for a in AGES if a in text), None)


def match_icon(region, tpl):
    """Best similarity 0-1, however far the green progress bar has come.

    The bar only dims the red channel by a fixed factor, which correlation does not care about.
    The icon is split into vertical strips, and the worst one (the edge of the bar) is ignored.
    """
    if tpl.shape[0] > region.shape[0] or tpl.shape[1] > region.shape[1]:
        return 0.0
    red, tpl_red = region[:, :, 2], tpl[:, :, 2]
    edges = np.linspace(0, tpl.shape[1], STRIPS + 1).astype(int)
    columns = region.shape[1] - tpl.shape[1] + 1
    maps = []
    for a, b in zip(edges, edges[1:]):
        strip = tpl_red[:, a:b]
        if strip.std() < 4:  # a single-coloured strip says nothing
            continue
        res = cv2.matchTemplate(red, strip, cv2.TM_CCOEFF_NORMED)[:, a:a + columns]
        # A single-coloured background gives random correlation, so zero it
        f = red.astype(np.float32)
        size, spot = (b - a, tpl.shape[0]), dict(anchor=(0, 0), borderType=cv2.BORDER_CONSTANT)
        mean = cv2.boxFilter(f, -1, size, **spot)
        var = cv2.boxFilter(f * f, -1, size, **spot) - mean * mean
        flat = var[:res.shape[0], a:a + columns] < 4
        maps.append(np.where(flat, 0, np.nan_to_num(res)))
    if len(maps) < 3:
        return 0.0
    return float(np.sort(np.stack(maps), axis=0)[1:].mean(axis=0).max())


def queue_icons(region):
    """(middle of the icon, the same with some margin, waiting) for each occupied slot in the queue.

    An occupied slot is recognised by its single-coloured frame. An icon waiting behind something else in
    the same building has an orange layer, which lifts even the darkest red values.
    """
    icons = []
    left, top, width, height = ICON_BOX
    if region.shape[0] <= SLOT_PITCH:
        return []
    for x in range(0, region.shape[1] - SLOT_PITCH + 3, SLOT_PITCH):
        # Single-coloured bright line at top and bottom, darker just below the top one. Ratios also work when the menu dims the picture
        top_line, below, bottom_line = (region[y, x + 4:x + 68].astype(float) for y in (1, 2, 73))
        if (max(top_line.std(axis=0).max(), bottom_line.std(axis=0).max()) > 3
                or min(top_line.mean(), bottom_line.mean()) < 10
                or top_line.mean() < 2 * below.mean()):
            break
        y, a = slice(top - SLACK, top + height + SLACK), x + left
        slot = region[4:70, x + 4:x + 68]
        waiting = np.percentile(slot[:, :, 2], 5) > 100 and np.percentile(slot[:, :, 0], 5) < 60
        icons.append((region[top:top + height, a:a + width],
                      region[y, a - SLACK:a + width + SLACK], bool(waiting)))
    return icons


def load_templates(folder=TEMPLATE_DIR):
    """Read name.png and any variants name_2.png, name_3.png ..."""
    result = {}
    for name in TC_ITEMS + ECO_TECHS + WAR_TECHS + AGE_ITEMS + OTHER_TECHS:
        files = [folder / f"{name}.png", *sorted(folder.glob(f"{name}_[0-9].png"))]
        images = [cv2.imdecode(np.fromfile(f, np.uint8), cv2.IMREAD_COLOR)
                  for f in files if f.exists()]
        if images:
            result[name] = images
    return result


class IconLibrary:
    """Compares one icon with all known ones at once. Same measure as match_icon, just much faster."""

    def __init__(self):
        self.names = []
        self.strips = np.zeros((0, STRIPS, ICON_BOX[3] * ICON_BOX[2] // STRIPS), np.float32)
        self.useful = np.zeros((0, STRIPS), bool)

    @staticmethod
    def _normalize(icons):
        """(n, height, width) -> normalised strips (n, STRIPS, pixels) and their spread."""
        n, height, width = icons.shape
        strips = icons.reshape(n, height, STRIPS, width // STRIPS).transpose(0, 2, 1, 3).reshape(n, STRIPS, -1)
        strips = strips.astype(np.float32)
        strips -= strips.mean(axis=2, keepdims=True)
        std = strips.std(axis=2)
        return strips / np.maximum(np.linalg.norm(strips, axis=2, keepdims=True), 1e-6), std

    def add(self, name, icon):
        strips, std = self._normalize(icon[None, :, :, 2])
        self.names.append(name)
        self.strips = np.concatenate([self.strips, strips])
        self.useful = np.concatenate([self.useful, std >= 4])

    def best(self, padded):
        """(name, similarity) of the best icon, searched SLACK pixels in every direction."""
        if not self.names:
            return None, 0.0
        width, height = ICON_BOX[2:]
        windows = np.lib.stride_tricks.sliding_window_view(padded[:, :, 2], (height, width))
        patches, std = self._normalize(windows.reshape(-1, height, width))
        patches[std < 2] = 0
        scores = np.einsum("nsp,osp->nos", self.strips, patches)  # icon, position, strip
        scores = np.where(self.useful[:, None], scores, np.nan)
        lowest = np.nanmin(scores, axis=2)  # the edge of the bar is ignored
        count = self.useful.sum(axis=1)
        mean = (np.nansum(scores, axis=2) - lowest) / np.maximum(count - 1, 1)[:, None]
        mean[count < 3] = 0
        result = mean.max(axis=1)
        i = int(result.argmax())
        return self.names[i], float(result[i])


class ScreenSource:
    def __init__(self, monitor):
        self.sct = mss.mss()
        self.origin = self.sct.monitors[monitor]

    def grab(self, roi):
        box = {**roi, "left": roi["left"] + self.origin["left"],
               "top": roi["top"] + self.origin["top"]}
        return np.asarray(self.sct.grab(box))[:, :, :3].copy()


class ImageSource:
    """A saved screenshot instead of the screen, for offline tests."""

    def __init__(self, path):
        self.image = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
        if self.image is None:
            raise ValueError(f"Cannot read the image: {path}")

    def grab(self, roi):
        t, l = roi["top"], roi["left"]
        return self.image[t:t + roi["height"], l:l + roi["width"]].copy()


class Vision:
    def __init__(self, source, rois, threshold, templates=None, unknown_dir=None):
        self.source = source
        self.rois = rois
        self.threshold = threshold
        self.templates = load_templates() if templates is None else templates
        self.ocr = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
        self._ocr_cache = {}
        self.unknown_dir = unknown_dir  # save unknown icons here, so they can be named
        self.known = IconLibrary()
        for name, images in self.templates.items():
            for image in images:
                self.known.add(name, image)
        for f in sorted(UNIT_DIR.glob("*.png")):
            self.known.add(UNIT + f.stem.split("-")[0], ImageSource(f).image)
        self.age_icon = False  # did an age-up occupy the TC in the last reading?
        self.queued_units = ()  # the type of each military unit in the queue in the last reading
        self.unknown = IconLibrary()
        if unknown_dir:
            unknown_dir.mkdir(parents=True, exist_ok=True)
            for f in sorted(unknown_dir.glob("*.png")):
                self.unknown.add(f.stem, ImageSource(f).image)

    def read_text(self, roi_name):
        img = self.source.grab(self.rois[roi_name])
        if img.size == 0:  # outside a cropped test image
            return ""
        cached = self._ocr_cache.get(roi_name)
        if cached is not None and cv2.absdiff(img, cached[0]).max() < 12:
            return cached[1]  # unchanged field: save the OCR call
        if roi_name.endswith("_vills_box") or roi_name == "villagers_box":
            # White digits on top of the icon: in the darkest colour channel, yellow gold and red meat disappear
            gray = img.min(axis=2)
        else:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        scale = 48 / gray.shape[0]
        big = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        big = cv2.copyMakeBorder(big, 8, 8, 16, 16, cv2.BORDER_REPLICATE)
        result, _ = self.ocr(cv2.cvtColor(big, cv2.COLOR_GRAY2BGR),
                             use_det=False, use_cls=False, use_rec=True)
        text = result[0][0] if result and float(result[0][1]) >= 0.5 else ""
        self._ocr_cache[roi_name] = (img, text)
        return text

    def score(self, region, name):
        return max((match_icon(region, t) for t in self.templates.get(name, ())), default=0.0)

    def identify(self, icon, padded):
        """The name of the icon, or "unknown". New unknown icons are saved once."""
        name, score = self.known.best(padded)
        if score >= self.threshold:
            return name
        if (self.unknown_dir and len(self.unknown.names) < MAX_UNKNOWN
                and self.unknown.best(padded)[1] < self.threshold):
            self.unknown.add("unknown", icon)
            path = self.unknown_dir / f"{time.strftime('%Y%m%d_%H%M%S')}_{len(self.unknown.names)}.png"
            cv2.imencode(".png", icon)[1].tofile(path)
        return "unknown"

    def read_queue(self):
        """(TC icon or None, number of TCs working, number of other icons in progress, upgrades in the queue).

        Each TC has its own icon in the queue. Other icons are almost always military; known upgrades are not counted.
        """
        region = self.source.grab(self.rois["queue_box"])
        icons = [(self.identify(icon, padded), waiting) for icon, padded, waiting in queue_icons(region)]
        found = {name for name, _ in icons}
        self.age_icon = any(name in AGE_ITEMS and not waiting for name, waiting in icons)
        self.queued_units = tuple(name[len(UNIT):] for name, _ in icons if name.startswith(UNIT))
        others = sum((name == "unknown" or name.startswith(UNIT)) and not waiting for name, waiting in icons)
        working = sum(name in TC_ITEMS and not waiting for name, waiting in icons)
        return next((n for n in (*TC_ITEMS, "unknown") if n in found), None), working, others, tuple(sorted(n for n in found - {"unknown", "villager", *AGE_ITEMS} if not n.startswith(UNIT)))

    def read_advancing(self):
        """The red bar behind the name of the age, seen at its left edge."""
        blue, green, red = cv2.split(self.source.grab(self.rois["age_bar"]))
        return float(((red > 80) & (green < 30) & (blue < 30)).mean()) > 0.6

    def read_civ(self, known):
        """The key in known ({name on screen: key}) for the civ in "name (Civ)" in the bottom panel when something is selected, otherwise None."""
        m = re.search(r"\(\s*([A-Za-z]+)", self.read_text("civ_box"))
        name = m[1].lower() if m else ""
        return known.get(name)

    def read_selected(self, units):
        """(unit, owner) of the selection. The owner is only read when the unit is in the list."""
        text = self.read_text("unit_box").strip()
        if len(text) < 4:
            return None, None
        name = difflib.get_close_matches(text.lower(), units, n=1, cutoff=0.85)
        return (name[0], self.read_owner()) if name else (None, None)

    def read_owner(self):
        """(player, civ) from the bottom panel, or None."""
        m = re.match(r"(.*)\(\s*([A-Za-z]{3,})", self.read_text("civ_box"))
        return (re.sub(r"\W", "", m[1]).lower(), m[2].lower()) if m else None

    def read_age(self):
        return parse_age(self.read_text("age_box"))

    def read(self, check_age=True, eco_fields=ECO_FIELDS):
        pop = parse_pop(self.read_text("pop_box"))
        if pop is None:
            return Reading()  # menu/lobby: skip the rest
        tc_item, tc_working, others, techs = self.read_queue()
        # The icon is the reliable sign. The bar was not seen in a match with Britons. The text then shows the NEXT age
        advancing = self.age_icon or self.read_advancing()
        eco = {f: parse_number(self.read_text(f"{f}_box"))
               for f in eco_fields}
        return Reading(
            pop=pop,
            wood=parse_number(self.read_text("wood_box")),
            food_vills=parse_number(self.read_text("food_vills_box")),
            idle_vills=parse_number(self.read_text("idle_vill_box")),
            tc_item=tc_item,
            tc_working=tc_working,
            techs=techs,
            units=self.queued_units,
            other_working=max(0, others - int(advancing and not self.age_icon)),  # the age-up shield does not count
            age=self.read_age() if check_age and not advancing else None,
            advancing=advancing,
            **eco,
        )
