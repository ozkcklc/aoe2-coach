<img src="assets/coach.png" alt="" width="96" align="right">

# AoE2 Coach

A voice coach for **Age of Empires II: Definitive Edition**. It runs next to the game, reads the numbers and icons on your screen, and tells you out loud what to do next: *"Build a house"*, *"Villager"*, *"Idle villager"*, *"Go to Castle Age"*.

**It is a training aid for beginners and for players who want to improve their game.** The goal is to build good habits, such as constant villager production, not getting housed and spending your resources, until you no longer need it.

- It only reads the screen and plays sounds. It **never** sends key presses or mouse clicks to the game, and it does not read or change the game's memory or files.
- It uses fixed rules, not an AI model. Screen reading (OCR) runs locally on your PC.

![The start window](docs/start-window.png)

**Watch the 30-second video** (with sound; the narrator is a computer voice):

<a href="https://cdn.jsdelivr.net/gh/ozkcklc/aoe2-coach@main/docs/video.mp4"><img src="docs/video-cover.jpg" alt="Play the video: Your Town Center is idle" width="240"></a>

## Fair play

Use the coach against the AI, in practice games, or with opponents who know about it and agree.

It gives advice during the match, including which units to make against an enemy unit you have selected. Your opponent does not have that help. I am not aware of an official ruling on tools like this one, so **do not use it in ranked games or tournaments** unless you have checked that the current rules allow it. You use it at your own risk.

## What it does

| Area | Examples |
| --- | --- |
| **Economy** | Town Center idle, idle villagers, houses, farms, boar and Loom, how to split villagers between food, wood and gold |
| **Ageing up** | When you can afford the next age, which buildings you still need, and a spoken plan for the next age |
| **Upgrades** | The next economy and military upgrade you can afford, skipping those your civ does not have |
| **Military** | When to add military buildings, when your army is too small, and when to attack or protect your villagers |
| **Counters** | Click an enemy unit to hear what to make against it, limited to units your civ has in your current age |
| **Resources** | Spend, sell or buy when resources pile up or run low |
| **Match report** | One line per match in `reports/matches.csv`: age-up times, Town Center idle time, housed time and average unspent wood |

The advice depends on your **map**, **civilization** and **strategy** (aggressive, balanced or defensive). The spoken languages are English, Danish, Spanish, Chinese, German and Turkish.

The build orders and villager splits are rules of thumb, not professional build orders. You can change them in `config.json`.

## Requirements

- Windows 10 or 11
- Age of Empires II: Definitive Edition **installed through Steam**
- A screen of at least **1920x1080**, with the game on the main monitor. It is developed and used at 3840x2160 (4K). 1920x1080, 1920x1200, 2560x1440 and 2560x1600 are supported but new: they are tested with scaled-down 4K screenshots, not yet in real matches
- The game language set to **English**, because the age, civ and unit names are read as text
- Python 3.12 and ffmpeg (the installer gets them for you)
- An internet connection for the installation and for creating the sounds

## Installation guide

No programming experience is needed. You only do this once.

### Step 1: Download the coach

1. Click the green **Code** button at the top of this page and choose **Download ZIP**.
2. Right-click the ZIP file, choose **Extract All**, and put the folder somewhere permanent, for example in `Documents`.

If you use Git, run `git clone https://github.com/ozkcklc/aoe2-coach.git` instead.

### Step 2: Run the installer

Open the folder and double-click **`Install.bat`**. It shows what it will do and waits for a key press before it starts. Then it:

1. installs Python 3.12 and ffmpeg, if you do not have them
2. installs the Python packages inside the folder
3. creates the icons from your own copy of the game, and the speech files

Leave the window open until it says **Finished**. The first run takes a while, because about 1,300 speech files are created. If something fails, run it again. It continues where it stopped.

Windows may show *"Windows protected your PC"*, because the file was downloaded from the internet. You can open `Install.bat` in Notepad to see exactly what it does. To run it, click **More info** and then **Run anyway**.

### Step 3: Set up the game

In the options of Age of Empires II: Definitive Edition, check that:

- the resolution is at least **1920x1080**
- the language is **English**
- the game is shown on your main monitor

### Step 4: Test it

1. Double-click `Start coach.bat`. The start window opens.
2. Press **Start coach** and start a game against the AI.
3. When the black window says `The coach is running`, it can see the game. You should soon hear the first message.

If something does not work, see [Troubleshooting](#troubleshooting).

### Updating

Download the new version, extract it over the old folder and run `Install.bat` again. Sounds that already exist are skipped. Your changes in `config.json` are overwritten, so keep a copy if you have made any.

### Manual installation

Only needed if `Install.bat` does not work on your PC.

<details>
<summary>Show the steps</summary>

**1. Python and ffmpeg**

Open the Start menu, type `cmd` and press Enter. Paste these two lines, one at a time:

```bat
winget install -e --id Python.Python.3.12
winget install -e --id Gyan.FFmpeg
```

**Close the window and open a new one**, so Windows can find the new programs. Then check that both work:

```bat
py -3.12 --version
ffmpeg -version
```

Each command should print a version number. If `winget` does not exist on your PC, install [Python 3.12](https://www.python.org/downloads/) and [ffmpeg](https://ffmpeg.org/download.html) by hand, and add ffmpeg to your `PATH`.

**2. Python packages**

Open the extracted folder, the one that contains `main.py`. Click the address bar at the top of the window, type `cmd` and press Enter. A terminal opens in that folder. Run:

```bat
py -3.12 -m venv venv
venv\Scripts\pip install -r requirements.txt
```

**3. Icons and sounds**

Images from the game and the speech files are not included, so your PC creates them. In the same terminal, run:

```bat
venv\Scripts\python make_icons.py
venv\Scripts\python make_units.py
venv\Scripts\python generate_sounds.py
```

- The first two read the icons from your own copy of the game.
- The last one creates about 1,300 speech files (roughly 140 MB) with Microsoft Edge's online text-to-speech service, so it takes a while. If it reports that some are missing, run it again. It continues where it stopped.

</details>

## Usage

1. Double-click `Start coach.bat`.
2. Choose map, civ, strategy, game speed and language, then press **Start coach**.
   - *Detect* finds your civ by itself the first time you select something of your own.
   - Game speed must match the lobby: 1.7 for Normal, 1.5 for Casual.
3. Switch to the game. The coach starts when it can see the top bar.

It stops by itself and saves the report when the match is over or the game is closed.

| Key | Action |
| --- | --- |
| F6 | Next profile |
| F7 | Farm alarm on/off |
| F8 | Choose map, civ and strategy again |
| F9 | Pause and resume |
| F12 | Hear the plan for the next age, or stop it |

Click **What do the sounds mean?** in the start window to hear and read about the messages.

## Settings

Everything can be adjusted in `config.json`. Some useful places:

| Setting | Meaning |
| --- | --- |
| `settings.cooldowns` | Minimum number of seconds between repeats of each message |
| `settings.house_margin` | The least free population space at which you are told to build a house, per age |
| `settings.house_production` | Extra warning time: free space per building that is making units (docks included), and the highest margin this can give |
| `settings.max_villagers` | Target number of villagers |
| `settings.monitor` | Which monitor to read |
| `profiles` | Population targets and villager splits per type of map |
| `strategies` | How each strategy adjusts the profile |

## Troubleshooting

**It keeps waiting for the top bar.** Check that the game is visible on the right monitor, that the resolution is at least 1920x1080, and that `Install.bat` finished without errors.

**Values are read incorrectly.** Take a screenshot and see what the coach reads:

```bat
venv\Scripts\python calibrate.py shot test.png
venv\Scripts\python main.py --image test.png
```

You can mark the fields by hand with `calibrate.py rois test.png`.

**"Cannot find AoE2DE in Steam".** The icons can only be created from the Steam version of the game.

**`ffmpeg` or `py` is not recognised.** Close the terminal, open a new one and try again.

**There is no sound.** Run `venv\Scripts\python check_sounds.py` to see what is missing, then `venv\Scripts\python generate_sounds.py`.

## Known limitations

- A lost Town Center is noticed because your maximum population drops. This does not work while the game shows a maximum of 200, for example with Huns. If you lose a house while a Town Center is idle, the coach can mistake it for a lost Town Center until they all work again.
- It cannot see a house that is already under construction.
- It cannot tell allies from enemies in team games.
- It does not see attacks coming. The warning to protect your villagers comes after you have lost some.

## Roadmap

Not done yet, most important first:

- [ ] **Confirm smaller screens in real matches.** If you play at 1920x1080 or 2560x1440, please open an issue and say how it works, preferably with a screenshot
- [ ] Ultrawide screens, which have not been tested
- [ ] **More game languages.** Age, civ and unit names can only be read in English today
- [ ] Have native speakers check the Spanish, Chinese, German and Turkish texts
- [ ] More spoken languages, starting with French and Portuguese

## Privacy

Matches are logged in `logs/` and `reports/` on your own PC, and nothing is uploaded. Only `generate_sounds.py` uses the internet, to turn the coach's fixed phrases into speech.

## Project structure

| File | Purpose |
| --- | --- |
| `main.py` | Main loop, hotkeys and logging |
| `logic.py` | The rules, without screen or sound |
| `vision.py` | Screen capture, text reading and icon recognition |
| `audio.py` | Sound queue with priorities and cooldowns |
| `setup_window.py` | The start window |
| `game_window.py` | Detects when the game is closed or the match is over |
| `report.py` | The match report |
| `Install.bat`, `Start coach.bat` | Install and start the coach |
| `calibrate.py` | Screenshots and calibration |
| `generate_sounds.py`, `check_sounds.py` | Create and check the speech files |
| `make_icons.py`, `make_units.py` | Create the icons from your own copy of the game |
| `make_civs.py`, `make_maps.py`, `make_counters.py` | Update `civs.json`, `maps.json` and `counters.json` after a game patch |
| `config.json`, `languages.json` | Settings and translations |

## Development

```bat
venv\Scripts\python -m pytest
```

Tests that need screenshots from the game are skipped, because those are not in the repository.

Bug reports and pull requests are welcome. Reports from other screen sizes, and corrections from native speakers of the translated languages, would help the most.

## License

The code is released under the [MIT License](LICENSE).

The license covers this project's own code and text only. It does not cover Age of Empires II, its images or its names. Apart from the promotional video and its cover picture, no images from the game are included, and there are no sound files from the game. The icons you create are for your own use, so please do not redistribute them.

**The video** (`docs/video.mp4` and `docs/video-cover.jpg`) is not covered by the MIT License:

- Age of Empires II: Definitive Edition © Microsoft Corporation. "Your Town Center is idle" was created under Microsoft's ["Game Content Usage Rules"](https://www.xbox.com/en-US/developers/rules) using assets from Age of Empires II: Definitive Edition, and it is not endorsed by or affiliated with Microsoft.
- Music: "Village Consort" Kevin MacLeod ([incompetech.com](https://incompetech.com)). Licensed under Creative Commons: By Attribution 4.0 License, http://creativecommons.org/licenses/by/4.0/

Age of Empires II: Definitive Edition © Microsoft Corporation. This is an unofficial fan project. It is not endorsed by or affiliated with Microsoft.
