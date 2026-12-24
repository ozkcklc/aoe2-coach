"""Show whether any sound files, translations or cooldowns are missing."""
import json
from pathlib import Path

import audio
import generate_sounds

HERE = Path(__file__).parent
config = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
languages = json.loads((HERE / "languages.json").read_text(encoding="utf-8"))
sounds = generate_sounds.wanted()
missing = [f"{c}/{n}" for c, n in sounds if not (HERE / "sounds" / c / f"{n}.wav").exists()]
danish = {n for c, n in sounds if c == "da"}
print("Missing sound:", ", ".join(missing[:12]) or "none", f"({len(missing)} of {len(sounds)})")
for code in languages:
    known = {n for c, n in sounds if c in (code, "en")}
    print(f"Missing text in {code}:", ", ".join(danish - known) or "none")
print("Without text:", ", ".join(set(audio.PRIORITY) - danish) or "none")
print("Missing cooldown:", ", ".join({audio.SAME_COOLDOWN.get(n, n) for n in audio.PRIORITY} - set(config["settings"]["cooldowns"])) or "none")
