# Space widget

A live spaceship cockpit across the top of your Linux desktop. It sits on the
wallpaper, behind your windows, and most of it is see-through.

![The widget: a clock, computer gauges, weather, the moon, the night sky and the solar system](picture.png)

- **Clock:** the ship is the second hand, the blue planet is the minute hand and
  the ringed planet is the hour hand. The ship burns for half of each minute,
  flips, then brakes for the other half.
- **Computer:** processor, memory, free disk space, battery, network speed,
  plugged-in drives and music controls.
- **Weather and moon:** today, the next three days, sunrise, sunset and moon phase.
- **Backups:** when you last backed up, if you use Pika Backup. If you don't, it stays hidden.
- **Sky:** which planets are up right now, plus coming meteor showers, eclipses
  and other events.
- **Solar system:** where every planet really is today, and how long a message or
  a ship would take to get there.
- **Buttons:** open the small tools listed below. All four are customizable:
  you pick what each one opens, its words and its picture. See
  [Make the buttons your own](#make-the-buttons-your-own).

The positions are real and worked out on your computer. Only the Ring near Uranus
is made up. The numbers in these pictures are samples.

Click the four switches under the clock to change the colors:

![The four color choices: Deep space, Earth, Mars and Belt](colors.png)

## What you need

It was built and tested only on **Pop!_OS 24.04 with the COSMIC desktop**. It needs
a Wayland desktop that supports "layer shell", so it won't work on GNOME. Other
desktops are untested. The tool buttons open in COSMIC's own terminal.

```bash
sudo apt install gir1.2-gtklayershell-0.1 python3-gi-cairo
```

It uses the Fira Sans and Fira Sans Condensed fonts, which come with Pop!_OS.

## Start it

Download it, go into its folder, and choose your city:

```bash
git clone https://github.com/flip-and-burn/space-widget
cd space-widget
./tools-widget.py --city "London"
```

Show the widget:

```bash
setsid ./tools-widget.py > /dev/null 2>&1 &
```

Close it:

```bash
./tools-widget.py --quit
```

To change how see-through it is, edit `SOLID` near the top of `tools-widget.py`:
0 is clear and 1 is solid.

## Make the buttons your own

The four buttons start as "Tools", "Find duplicates", "PDF tools" and "Tonight's
sky", and you can change any of them. To do that,
click **Tools** on the widget and pick "Change the widget's buttons", or run:

```bash
./tools.py buttons
```

It asks which button to change, what it should open, the words on it and a picture.
It can open any tool in the list or your own `.py` or `.sh` script, wherever that is.
Type `none` to leave a button out. If you replace the **Tools** button, you can still
change things with the command above. The widget shows the change within a few seconds.

Your choices are saved in `~/.config/tools-widget-buttons.json`, not in this folder.
A button disappears if its script is missing when the widget looks for it.

## The tools

| File | What it does |
| --- | --- |
| `tools.py` | One menu for everything here. It also lists any script you add to the folder. |
| `pdf-tools.py` | Merges, splits, rotates and reads PDFs, and makes scans searchable. |
| `shred-duplicates.py` | Finds exact duplicate files, then asks before shredding the extras. |
| `sky.py` | Prints tonight's sky for your city or anywhere else. |
| `backup_reminder.py` | Shows when Pika Backup last finished, and if another backup is due. |

**Shredding is permanent.** `shred-duplicates.py` keeps one copy of everything and
does nothing until you type `shred`, but there is no undo. Add `--preview` to only
list the duplicates.

`pdf-tools.py` needs `qpdf`, `ocrmypdf` and `poppler-utils`. `shred-duplicates.py`
needs `bleachbit`.

## Privacy

Only the weather uses the internet. Setting your city sends the name you type to
Open-Meteo. After that, the widget sends the city's position, rounded to about 7
miles, every half hour. With no city set, it sends nothing. Your settings stay in
`~/.config`, outside this folder.

## Credits

- Weather data by [Open-Meteo.com](https://open-meteo.com/), under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Temperatures are
  rounded. Their free service is for non-commercial use.
- City search uses places from [GeoNames](https://www.geonames.org/), through Open-Meteo.
- Asteroid orbits come from NASA's Jet Propulsion Laboratory.

This is a fan project inspired by *The Expanse*. It isn't connected to or approved
by the people who make the books or the show.

The code is under the [MIT License](LICENSE).
