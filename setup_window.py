"""The start window: choose map, civ, strategy, speed and language while waiting in the lobby."""
import json
import tkinter as tk
import winsound
from pathlib import Path
from tkinter import ttk

from audio import sound_file

HERE = Path(__file__).parent
SAVED = HERE / "last_setup.json"
LANGUAGES = json.loads((HERE / "languages.json").read_text(encoding="utf-8"))
AUTO = "auto"
SPEEDS = ("1.7", "1.5")  # Normal/ranked and Casual
ROWS = 15  # the many civs are split into columns
FONT = ("Segoe UI", 12)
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
    text.tag_config("said", font=(*FONT, "bold"))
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


def ask(config):
    """Show the window. Return the choice, or None if it is closed with the X."""
    root = tk.Tk()
    root.title("AoE2 coach")
    root.attributes("-topmost", True)
    root.resizable(False, False)
    choice = {field: tk.StringVar(root, value) for field, value in load_last(config).items()}
    result = {}

    def radios(frame, field, values):
        for i, (key, text) in enumerate(values):
            tk.Radiobutton(frame, text=text, value=key, variable=choice[field],
                           font=FONT).grid(row=i % ROWS, column=i // ROWS, sticky="w")

    def draw():
        """Redraw everything when the language changes. The choices are kept."""
        for child in root.winfo_children():
            child.destroy()
        language = choice["language"].get()
        ui, values = LANGUAGES[language]["ui"], options(config, language)
        frames = {}
        for column, field in enumerate(("map", "civ", "strategy")):
            frames[field] = tk.LabelFrame(root, text=ui[field], font=(*FONT, "bold"), padx=12, pady=8)
            frames[field].grid(row=0, column=column, padx=10, pady=10, sticky="n")

        names = dict(values["map"])
        top = tk.LabelFrame(frames["map"], text=ui["top"], font=FONT, bd=0)
        top.pack(anchor="w")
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
        keys_help.grid(row=0, column=2, padx=10, pady=10, sticky="se")
        for row, key in enumerate(KEYS):
            tk.Label(keys_help, text=key, font=(*FONT, "bold")).grid(row=row, column=0, sticky="nw", padx=(0, 10))
            tk.Label(keys_help, text=ui[key], font=FONT, justify="left", wraplength=260).grid(row=row, column=1, sticky="w")
        speech = tk.LabelFrame(root, text=ui["language"], font=(*FONT, "bold"), padx=12, pady=4)
        speech.grid(row=1, column=0, columnspan=3, padx=10)
        for key, text in values["language"]:
            tk.Radiobutton(speech, text=text, value=key, variable=choice["language"], font=FONT,
                           command=draw).pack(side="left")
        speed = tk.LabelFrame(root, text=ui["speed"], font=(*FONT, "bold"), padx=12, pady=4)
        speed.grid(row=2, column=0, padx=10, pady=10, sticky="w")
        radios(speed, "speed", values["speed"])
        tk.Button(root, text=ui["info"], command=lambda: show_info(root, choice["language"].get()),
                  font=FONT, padx=10).grid(row=2, column=2, padx=10, sticky="e")
        tk.Button(root, text=ui["start"], command=start, font=("Segoe UI", 13, "bold"),
                  padx=20, pady=6).grid(row=2, column=0, columnspan=3, pady=12)

    def start(_event=None):
        result.update({field: var.get() for field, var in choice.items()})
        SAVED.write_text(json.dumps(result), encoding="utf-8")
        root.destroy()

    draw()
    root.bind("<Return>", start)
    root.focus_force()
    root.mainloop()
    return result or None
