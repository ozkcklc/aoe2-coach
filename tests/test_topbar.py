"""Reading a real cut-out of the top bar (3840x2160, Dark Age, one villager queued)."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from calibrate import TOP_REGION, align, find_anchor, place_rois  # noqa: E402
from logic import Reading  # noqa: E402
from make_icons import VILLAGER_ICON, render_player  # noqa: E402
from vision import AGE_ITEMS, ECO_TECHS, OTHER_TECHS, TC_ITEMS, WAR_TECHS, IconLibrary, ImageSource, ScreenshotSource, Vision, load_templates, match_icon, parse_age  # noqa: E402

if not (ROOT / "tests/data").exists():
    pytest.skip("needs screenshots from the game, which are not in the repository", allow_module_level=True)

BAR = ImageSource(ROOT / "tests/data/topbar_dark.png").image


class Source:
    def __init__(self, image):
        self.image = image

    grab = ImageSource.grab


@pytest.fixture(scope="module")
def villager():
    return load_templates()["villager"][0]


def test_reads_real_topbar():
    left, top, score = find_anchor(BAR)
    assert score > 0.99
    vision = Vision(Source(BAR), place_rois(left, top), 0.8)
    assert vision.read() == Reading((4, 5), 200, 0, 3, "villager", "dark", False, 150, 100, 0, 0, 0, 3, 1, 0, stone=200)


def test_reads_second_topbar_with_empty_queue():
    """From a scaled-down screenshot, scaled up again: blurred, but must still be readable."""
    image = ImageSource(ROOT / "tests/data/topbar_idle.png").image
    left, top, _ = find_anchor(image)
    vision = Vision(Source(image), place_rois(left, top), 0.85)
    assert vision.read() == Reading((7, 15), 190, 0, 4, None, "dark", False, 50, 100, 2, 0, 0, 6, 0, 0, stone=200)


def test_advancing_to_feudal():
    image = ImageSource(ROOT / "tests/data/topbar_advancing.png").image
    left, top, _ = find_anchor(image)
    vision = Vision(Source(image), place_rois(left, top), 0.85)
    assert vision.read() == Reading((23, 35), 385, 6, 4, "unknown", None, True, 360, 50, 7, 0, 0, 22, 0, 0, stone=200)


def screenshot(tmp_path, name, height, ui=1.0):
    """A whole screen of the given height with a real top bar, scaled the way the game would do it."""
    bar = ImageSource(ROOT / f"tests/data/{name}.png").image
    screen = np.zeros((round(2160 / ui), max(bar.shape[1], round(3840 / ui)), 3), np.uint8)
    screen[:bar.shape[0], :bar.shape[1]] = bar
    k = height / screen.shape[0]
    small = cv2.resize(screen, (round(screen.shape[1] * k), height), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(tmp_path / "screen.png"), small)
    return ScreenshotSource(tmp_path / "screen.png")


@pytest.mark.parametrize("height, ui", [(2160, 1), (1600, 1), (1440, 1), (1200, 1), (1080, 1), (2160, 0.8), (1440, 1.2)])
def test_other_screen_sizes(tmp_path, height, ui):
    expected = {"topbar_dark": Reading((4, 5), 200, 0, 3, "villager", "dark", False, 150, 100, 0, 0, 0, 3, 1, 0, stone=200),
                "topbar_idle": Reading((7, 15), 190, 0, 4, None, "dark", False, 50, 100, 2, 0, 0, 6, 0, 0, stone=200),
                "topbar_advancing": Reading((23, 35), 385, 6, 4, "unknown", None, True, 360, 50, 7, 0, 0, 22, 0, 0, stone=200)}
    for name, reading in expected.items():
        source = screenshot(tmp_path, name, height, ui)
        rois = align(source, TOP_REGION)
        assert rois and source.scale == pytest.approx(height / 2160 * ui, rel=0.01), name
        assert Vision(source, rois, 0.85).read() == reading, name


@pytest.mark.parametrize("height", [1440, 1080])
def test_queue_on_smaller_screens(tmp_path, height):
    roi = {"queue_box": {"top": 0, "left": 0, "width": 540, "height": 78}}
    for name, expected in {"queue_loom_villager": ("villager", 1, 0, ("loom",)), "queue_female_dimmed": ("villager", 1, 0, ()),
                           "queue_empty": (None, 0, 0, ()), "queue_three_tcs": ("villager", 3, 0, ())}.items():
        image = queue(name)[19:97, 1:] if name == "queue_three_tcs" else queue(name)
        screen = np.zeros((2160, 3840, 3), np.uint8)
        screen[:image.shape[0], :image.shape[1]] = image
        cv2.imwrite(str(tmp_path / "s.png"), cv2.resize(screen, (height * 16 // 9, height), interpolation=cv2.INTER_AREA))
        assert Vision(ScreenshotSource(tmp_path / "s.png"), roi, 0.85).read_queue() == expected, name


def test_finds_topbar_when_shifted():
    shifted = cv2.copyMakeBorder(BAR, 7, 0, 11, 0, cv2.BORDER_CONSTANT)
    left, top, _ = find_anchor(shifted)
    vision = Vision(Source(shifted), place_rois(left, top), 0.8)
    assert vision.read().pop == (4, 5)


@pytest.mark.parametrize("progress", range(0, 73, 6))
def test_villager_found_at_any_progress(villager, progress):
    """Remove the green layer to the right of the bar's edge (red is halved under the layer)."""
    queue = BAR[106:184].astype(np.float32)
    queue[:, progress:59, 2] *= 2
    noise = np.random.default_rng(progress).normal(0, 2, queue.shape)
    queue = np.clip(queue + noise, 0, 255).astype(np.uint8)
    assert match_icon(queue, villager) > 0.9


def test_villager_not_found_elsewhere(villager):
    assert match_icon(BAR[106:184, 80:], villager) < 0.5  # empty queue
    assert match_icon(BAR[:104], villager) < 0.7  # resource icons and people
    flipped = BAR[106:184, :73][:, ::-1]
    assert match_icon(flipped, villager) < 0.8  # similar, but below the limit of 0.85


def queue(name):
    return ImageSource(ROOT / f"tests/data/{name}.png").image


def test_real_queues(tmp_path):
    source = Source(queue("queue_loom_villager"))
    roi = {"queue_box": {"top": 0, "left": 0, "width": 600, "height": 78}}
    vision = Vision(source, roi, 0.85, unknown_dir=tmp_path)
    assert vision.read_queue() == ("villager", 1, 0, ("loom",))  # Loom in progress, villager waiting
    source.image = queue("queue_female_dimmed")
    assert vision.read_queue() == ("villager", 1, 0, ())
    source.image = queue("queue_empty")
    assert vision.read_queue() == (None, 0, 0, ())
    assert not list(tmp_path.iterdir())


def test_three_tcs(tmp_path):
    image = cv2.copyMakeBorder(queue("queue_three_tcs")[19:97, 1:], 0, 0, 0, 300, cv2.BORDER_CONSTANT)
    roi = {"queue_box": {"top": 0, "left": 0, "width": 540, "height": 78}}
    vision = Vision(Source(image), roi, 0.85, unknown_dir=tmp_path)
    assert vision.read_queue() == ("villager", 3, 0, ())
    assert not list(tmp_path.iterdir())


def test_unknown_icon_is_saved_once(tmp_path):
    roi = {"queue_box": {"top": 0, "left": 0, "width": 600, "height": 78}}
    templates = {"loom": load_templates()["loom"]}
    vision = Vision(Source(queue("queue_loom_villager")), roi, 0.85, templates, tmp_path)
    assert vision.read_queue()[0] == "loom"
    vision.known = IconLibrary()
    for _ in range(3):
        assert vision.read_queue() == ("unknown", 0, 1, ())
    assert len(list(tmp_path.iterdir())) == 2  # villager + loom


def test_reads_civ():
    image = ImageSource(ROOT / "tests/data/panel_byzantines.png").image
    h, w = image.shape[:2]
    vision = Vision(Source(image), {"civ_box": {"top": 0, "left": 0, "width": w, "height": h}}, 0.85)
    assert vision.read_civ({"byzantines": "byzantines", "britons": "britons"}) == "byzantines"
    assert vision.read_civ({"britons": "britons"}) is None


@pytest.mark.parametrize("name", ["Elite Skirmisher", "Siege Onager", "Heavy Scorpion", "Paladin", "Mangudai", "Monk"])
def test_reads_enemy_unit(name):
    """The name drawn in the style of the game on top of the real panel."""
    from PIL import Image, ImageDraw, ImageFont
    counters = json.loads((ROOT / "counters.json").read_text(encoding="utf-8"))
    owner = ImageSource(ROOT / "tests/data/panel_byzantines.png").image
    h, w = owner.shape[:2]
    panel = cv2.resize(ImageSource(ROOT / "tests/data/panel_builder.png").image[:, 160:], (480, 42))
    drawn = Image.fromarray(panel[:, :, ::-1].copy())
    ImageDraw.Draw(drawn).text((15, 7), name, font=ImageFont.truetype("timesbd.ttf", 31), fill=(70, 25, 20))
    image = np.vstack([cv2.copyMakeBorder(owner, 0, 0, 0, 480 - w, cv2.BORDER_REPLICATE), np.array(drawn)[:, :, ::-1]])
    rois = {"civ_box": {"top": 0, "left": 0, "width": w, "height": h},
            "unit_box": {"top": h, "left": 0, "width": 480, "height": 42}}
    vision = Vision(Source(image), rois, 0.85)
    assert vision.read_selected([n.lower() for n in counters]) == (name.lower(), ("oz", "byzantines"))


def test_own_builder_is_not_a_unit_to_counter():
    counters = json.loads((ROOT / "counters.json").read_text(encoding="utf-8"))
    image = ImageSource(ROOT / "tests/data/panel_builder.png").image
    vision = Vision(Source(image), {"unit_box": {"top": 0, "left": 0, "width": 480, "height": 42}}, 0.85)
    assert vision.read_text("unit_box") == "Builder"
    assert vision.read_selected([n.lower() for n in counters]) == (None, None)


@pytest.mark.parametrize("count", [8, 47, 99, 106, 120, 134])
def test_total_villagers_up_to_three_digits(count):
    from PIL import Image, ImageDraw, ImageFont
    left, top, _ = find_anchor(BAR)
    picture = Image.fromarray(BAR[:, :, ::-1].copy())
    draw = ImageDraw.Draw(picture)
    draw.rectangle((left + 858, top + 57, left + 873, top + 79), fill=(5, 5, 5))
    draw.text((left + 873, top + 80), str(count), font=ImageFont.truetype("timesbd.ttf", 26), fill="white",
              anchor="rb", stroke_width=1, stroke_fill="black")
    vision = Vision(Source(np.array(picture)[:, :, ::-1]), place_rois(left, top), 0.85, {})
    assert vision.read(False, ("villagers",)).villagers == count


@pytest.mark.parametrize("height", [1440, 1080])
def test_villager_counts_on_smaller_screens(tmp_path, height):
    from PIL import Image, ImageDraw, ImageFont
    left, top, _ = find_anchor(BAR)
    box = place_rois(left, top)["villagers_box"]
    right, middle = box["left"] + box["width"] - 5, box["top"] + box["height"] // 2
    font = ImageFont.truetype("timesbd.ttf", 28)
    vision = Vision(Source(BAR), place_rois(left, top), 0.85, {})
    for count in (0, 2, 5, 8, 12, 17, 28, 44, 99, 106, 120):
        picture = Image.new("RGB", (3840, 2160))
        picture.paste(Image.fromarray(BAR[:, :, ::-1]))
        draw = ImageDraw.Draw(picture)
        draw.rectangle((right - 16, box["top"] + 1, right + 1, box["top"] + box["height"] - 2), fill=(0, 0, 0))
        draw.text((right, middle), str(count), font=font, fill="white", anchor="rm", stroke_width=1, stroke_fill="black")
        picture.resize((height * 16 // 9, height), Image.Resampling.BOX).save(tmp_path / "s.png")
        vision.source = ScreenshotSource(tmp_path / "s.png")
        assert vision.read(False, ("villagers",)).villagers == count


def test_game_icons_match_what_was_seen_on_screen():
    library = IconLibrary()
    for name, images in load_templates().items():
        for image in images:
            library.add(name, image)
    assert set(library.names) == set(TC_ITEMS + ECO_TECHS + WAR_TECHS + AGE_ITEMS + OTHER_TECHS)
    for name in ("wheelbarrow", "hand_cart", "loom", "forging", "scale_barding", "chain_barding", "plate_barding"):
        seen = ImageSource(ROOT / f"tests/data/seen/{name}.png").image
        found, score = library.best(cv2.copyMakeBorder(seen, 2, 2, 2, 2, cv2.BORDER_REPLICATE))
        assert found == name and score > 0.95


@pytest.mark.parametrize("file,kind", [("knight", "knights"), ("cavalier", "knights"), ("cataphract_waiting", "knights")])
def test_units_seen_in_real_matches(file, kind):
    vision = Vision(Source(np.zeros((10, 10, 3), np.uint8)), {}, 0.85)
    seen = ImageSource(ROOT / f"tests/data/seen/unit_{file}.png").image
    name, score = vision.known.best(cv2.copyMakeBorder(seen, 2, 2, 2, 2, cv2.BORDER_REPLICATE))
    assert name == f"unit:{kind}" and score > 0.93


def test_female_villager_in_every_player_color():
    """Her dress has the player colour. Only the red channel is used, so every colour is a number from 0 to 255."""
    vision = Vision(Source(np.zeros((10, 10, 3), np.uint8)), {}, 0.85)
    seen = ImageSource(ROOT / "tests/data/seen/villager_cyan.png").image  # from a real match
    icons = {"cyan": seen}
    for red in range(0, 256, 15):
        icons[red] = render_player(VILLAGER_ICON, red)
    for color, icon in icons.items():
        name, score = vision.known.best(cv2.copyMakeBorder(icon, 2, 2, 2, 2, cv2.BORDER_REPLICATE))
        assert name == "villager" and score > 0.93, color


@pytest.mark.parametrize("file, name", [
    ("man_at_arms_colored", "man_at_arms"), ("long_swordsman_colored", "long_swordsman"),
    ("unit_militia_waiting", "unit:infantry"), ("unit_man_at_arms_cyan", "unit:infantry"),
    ("unit_long_swordsman_cyan", "unit:infantry"), ("unit_teutonic_knight_cyan", "unit:infantry"),
    ("unit_teutonic_knight_yellow", "unit:infantry")])
def test_military_in_other_player_colors(file, name):
    """Icons that were unknown in two real matches as cyan and yellow."""
    vision = Vision(Source(np.zeros((10, 10, 3), np.uint8)), {}, 0.85)
    seen = ImageSource(ROOT / f"tests/data/seen/{file}.png").image
    found, score = vision.known.best(cv2.copyMakeBorder(seen, 2, 2, 2, 2, cv2.BORDER_REPLICATE))
    assert found == name and score > 0.87


def test_icons_are_not_mixed_up():
    """The right icon must win clearly, also when two look alike."""
    images = [(n, i) for n, group in load_templates().items() for i in group]
    for a, x in images:
        padded = cv2.copyMakeBorder(x, 2, 2, 2, 2, cv2.BORDER_REPLICATE)
        assert match_icon(padded, x) > 0.98, a
        for b, y in images:
            if a != b:
                # The swordsmen and the mining upgrades look almost alike, but on screen the right icon matches above 0.99
                limit = 0.98 if {a, b} in ({"two_handed", "champion"}, {"gold_mining", "stone_mining"}, {"gold_shaft", "stone_shaft"}) else 0.9
                assert match_icon(padded, y) < limit, (a, b)


def test_age_text():
    assert parse_age("TDark Age") == "dark"
    assert parse_age("Castle Age") == "castle"
    assert parse_age("") is None


@pytest.mark.parametrize("age", ["feudal", "castle", "imperial"])
def test_age_up_is_seen_on_the_queue_icon_without_the_red_bar(age):
    """From a match with Britons where the bar was not seen, so the coach asked for villagers while advancing."""
    vision = Vision(Source(np.zeros((10, 10, 3), np.uint8)), {}, 0.85)
    seen = ImageSource(ROOT / f"tests/data/seen/{age}_age.png").image
    padded = cv2.copyMakeBorder(seen, 2, 2, 2, 2, cv2.BORDER_REPLICATE)
    name, score = vision.known.best(padded)
    assert name == f"{age}_age" and score > 0.95


def test_age_icon_means_advancing(monkeypatch):
    import vision as module
    vision = Vision(Source(np.zeros((10, 10, 3), np.uint8)), {"queue_box": {"top": 0, "left": 0, "width": 5, "height": 5}}, 0.85)
    monkeypatch.setattr(vision, "identify", lambda icon, padded: icon)
    for icons, expected in (([("feudal_age", None, False)], True), ([("villager", None, False)], False),
                            ([("castle_age", None, True), ("villager", None, False)], False)):
        monkeypatch.setattr(module, "queue_icons", lambda region, scaled=False, icons=icons: icons)
        item, working, others, techs = vision.read_queue()
        assert vision.age_icon is expected and others == 0 and techs == ()
