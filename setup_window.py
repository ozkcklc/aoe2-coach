"""The start window: choose map, civ, strategy, speed and language while waiting in the lobby."""
import ctypes
import json
import tkinter as tk
import winsound
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageTk

from audio import sound_file

HERE = Path(__file__).parent
SAVED = HERE / "last_setup.json"
LANGUAGES = json.loads((HERE / "languages.json").read_text(encoding="utf-8"))
AUTO = "auto"
SPEEDS = ("1.7", "1.5")  # Normal/ranked and Casual
ROWS = 15  # the many civs are split into columns
FONT = ("Segoe UI", 12)
TITLE = ("Georgia", 24, "bold")
ASSETS = HERE / "assets"
NIGHT, PANEL, LINE, CREAM, GOLD, RED = "#131c30", "#1c2843", "#3b4a6b", "#fbf1da", "#ffc94d", "#a5332c"
KEYS = ("F6", "F7", "F8", "F9", "F12")  # as in main.py; the texts are in languages.json


def options(config, language="da"):
    """{field: [(key, text)]} for the window. Map and civ names are in English, as in the game."""
    ui = LANGUAGES[language]["ui"]
    return {
        "map": [(k, ui["other"] if k == "other" else m["label"]) for k, m in config["maps"].items()],
        "civ": [(AUTO, ui["auto"])] + [(k, c["label"]) for k, c in config["civs"].items() if "label" in c],
        "strategy": [(k, ui[k]) for k in config["strategies"]],
        "speed": [(k, ui[k]) for k in SPEEDS],
        "language": [(k, v["name"]) for k, v in LANGUAGES.items()],
    }


def load_last(config):
    """The last choice. If it is missing or no longer exists, the first one / balanced is used."""
    try:
        saved = json.loads(SAVED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    defaults = {"map": next(iter(config["maps"])), "civ": AUTO, "strategy": "medium",
                "speed": str(config["settings"]["game_speed"]), "language": "en"}
    valid = {field: {k for k, _ in values} for field, values in options(config).items()}
    return {f: saved.get(f) if saved.get(f) in valid[f] else defaults[f] for f in defaults}


def jump_to_letter(box, event):
    """Press a letter to jump to the next map that starts with it."""
    names, letter = box["values"], event.char.lower()
    if not letter.isalnum():
        return
    after = box.current() + 1
    for i in (*range(after, len(names)), *range(after)):
        if names[i].lower().startswith(letter):
            box.current(i)
            box.event_generate("<<ComboboxSelected>>")
            return


def explained(language):
    """[(sound, what the coach says, what it means)] in the chosen language."""
    from generate_sounds import wanted  # only when the list is opened
    sounds = wanted()
    return [(name, (sounds.get((language, name)) or sounds["en", name])[0], meaning)
            for name, meaning in LANGUAGES[language]["info"].items()]


def show_info(root, language):
    """The list of what the coach can say. Press a button to hear the sound."""
    ui = LANGUAGES[language]["ui"]
    window = tk.Toplevel(root)
    window.title(ui["info"])
    window.attributes("-topmost", True)
    window.transient(root)
    tk.Button(window, text=ui["close"], command=window.destroy, font=FONT, padx=16).pack(side="bottom", pady=10)
    bar = tk.Scrollbar(window)
    bar.pack(side="right", fill="y")
    text = tk.Text(window, font=FONT, width=78, height=24, wrap="word", padx=14, pady=10, yscrollcommand=bar.set)
    text.pack(side="left", fill="both", expand=True)
    bar.config(command=text.yview)
    text.tag_config("said", font=(*FONT, "bold"), foreground=GOLD)
    text.tag_config("meaning", lmargin1=52, lmargin2=52, spacing3=8)
    for name, said, meaning in explained(language):
        path = str(sound_file(name, language))
        text.window_create("end", window=tk.Button(text, text="▶", font=("Segoe UI", 9), command=lambda p=path: winsound.PlaySound(
            p, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)))
        text.insert("end", f"  {said}\n", "said", f"{meaning}\n", "meaning")
    text.config(state="disabled")
    window.bind("<Escape>", lambda _e: window.destroy())
    window.focus_set()
    return window


def dress(root):
    """The coach's colors and icon for every widget created after this."""
    # without its own id, Windows shows Python's icon in the taskbar
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("aoe2.coach")
    root.iconbitmap(default=str(ASSETS / "coach.ico"))
    root.config(bg=NIGHT)
    for option, value in {
        "*background": PANEL, "*foreground": CREAM, "*activeBackground": LINE, "*activeForeground": CREAM,
        "*Toplevel.background": NIGHT, "*Labelframe.foreground": GOLD, "*Labelframe.relief": "flat",
        "*Radiobutton.indicatorOn": False, "*Radiobutton.selectColor": RED,
        "*Radiobutton.relief": "flat", "*Radiobutton.offRelief": "flat", "*Radiobutton.borderWidth": 1,
        "*Radiobutton.padX": 8, "*Radiobutton.anchor": "w", "*Button.background": LINE, "*Button.relief": "flat",
        "*Button.activeBackground": RED, "*TCombobox*Listbox.selectBackground": RED,
        "*TCombobox*Listbox.selectForeground": CREAM,
    }.items():
        root.option_add(option, value)
    style = ttk.Style(root)
    style.theme_use("clam")  # the Windows theme ignores colors
    style.configure("TCombobox", background=LINE, foreground=CREAM, arrowcolor=GOLD, bordercolor=LINE,
                    lightcolor=PANEL, darkcolor=PANEL, padding=4)
    for name, color in (("fieldbackground", NIGHT), ("selectbackground", NIGHT), ("selectforeground", CREAM)):
        style.map("TCombobox", **{name: [("readonly", color)]})


def ask(config):
    """Show the window. Return the choice, or None if it is closed with the X."""
    root = tk.Tk()
    root.title("AoE2 Coach")
    dress(root)
    with Image.open(ASSETS / "coach.png") as image:
        medal = ImageTk.PhotoImage(image.resize((84, 84), Image.LANCZOS), master=root)
    root.attributes("-topmost", True)
    root.resizable(False, False)
    choice = {field: tk.StringVar(root, value) for field, value in load_last(config).items()}
    result = {}

    def radios(frame, field, values):
        for i, (key, text) in enumerate(values):
            tk.Radiobutton(frame, text=text, value=key, variable=choice[field],
                           font=FONT).grid(row=i % ROWS, column=i // ROWS, sticky="ew")

    def draw():
        """Redraw everything when the language changes. The choices are kept."""
        for child in root.winfo_children():
            child.destroy()
        language = choice["language"].get()
        ui, values = LANGUAGES[language]["ui"], options(config, language)
        header = tk.Frame(root, bg=NIGHT)
        header.grid(row=0, column=0, columnspan=3, sticky="ew", padx=10, pady=(8, 0))
        tk.Label(header, image=medal, bg=NIGHT).pack(side="left")
        tk.Label(header, text="AoE2 Coach", font=TITLE, fg=GOLD, bg=NIGHT).pack(side="left", padx=12)
        speech = tk.LabelFrame(header, text=ui["language"], font=(*FONT, "bold"), padx=8, pady=2)
        speech.pack(side="right")
        for key, text in values["language"]:
            tk.Radiobutton(speech, text=text, value=key, variable=choice["language"], font=FONT,
                           command=draw).pack(side="left")
        frames = {}
        for column, field in enumerate(("map", "civ", "strategy")):
            frames[field] = tk.LabelFrame(root, text=ui[field], font=(*FONT, "bold"), padx=12, pady=8)
            frames[field].grid(row=1, column=column, padx=10, pady=10, sticky="new")

        names = dict(values["map"])
        top = tk.LabelFrame(frames["map"], text=ui["top"], font=FONT, bd=0)
        top.pack(fill="x")
        top.columnconfigure(0, weight=1)
        radios(top, "map", [(k, names[k]) for k in config["top_maps"]])
        # "Other map" comes last in the list, the rest alphabetically
        keys = sorted(names, key=lambda k: (k == "other", names[k].lower()))
        tk.Label(frames["map"], text=ui["others"], font=FONT).pack(anchor="w", pady=(8, 0))
        box = ttk.Combobox(frames["map"], values=[names[k] for k in keys], state="readonly", font=FONT, height=20)
        box.pack(anchor="w")
        show = lambda *_: box.current(keys.index(choice["map"].get()))  # noqa: E731
        show()
        box.bind("<<ComboboxSelected>>", lambda _e: choice["map"].set(keys[box.current()]))
        box.bind("<Key>", lambda e: jump_to_letter(box, e))
        for button in top.winfo_children():
            button.config(command=show)

        radios(frames["civ"], "civ", values["civ"])
        radios(frames["strategy"], "strategy", values["strategy"])
        keys_help = tk.LabelFrame(root, text=ui["keys"], font=(*FONT, "bold"), padx=12, pady=8)
        keys_help.grid(row=1, column=2, padx=10, pady=10, sticky="se")
        for row, key in enumerate(KEYS):
            tk.Label(keys_help, text=key, font=(*FONT, "bold")).grid(row=row, column=0, sticky="nw", padx=(0, 10))
            tk.Label(keys_help, text=ui[key], font=FONT, justify="left", wraplength=260).grid(row=row, column=1, sticky="w")
        speed = tk.LabelFrame(root, text=ui["speed"], font=(*FONT, "bold"), padx=8, pady=2)
        speed.grid(row=2, column=0, columnspan=2, padx=10, pady=(0, 10), sticky="w")
        for key, text in values["speed"]:
            tk.Radiobutton(speed, text=text, value=key, variable=choice["speed"], font=FONT).pack(side="left")
        tk.Button(root, text=ui["info"], command=lambda: show_info(root, choice["language"].get()),
                  font=FONT, padx=10).grid(row=2, column=2, padx=10, pady=(0, 10), sticky="e")
        tk.Button(root, text=ui["start"], command=start, font=("Georgia", 15, "bold"),
                  bg=RED, activebackground=GOLD, activeforeground=NIGHT, padx=24, pady=4).grid(row=2, column=0, columnspan=3, pady=(0, 10))

    def start(_event=None):
        result.update({field: var.get() for field, var in choice.items()})
        SAVED.write_text(json.dumps(result), encoding="utf-8")
        root.destroy()

    draw()
    root.bind("<Return>", start)
    root.focus_force()
    root.mainloop()
    return result or None
