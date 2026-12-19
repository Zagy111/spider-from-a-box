<div align="center">

# Spider from a Box

**A box appears on your Windows desktop. Something climbs out. It lives there now.**

![A box opens and a spider climbs out](docs/gifs/unbox.gif)

![Windows 10/11](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)
![pygame 2.6.1](https://img.shields.io/badge/pygame-2.6.1-5C9E31)

</div>

The spider is drawn from real braille characters (`⠁⠂⣿`) and walks with real legs: every foot sticks to
a spot on the screen, and each knee is solved with inverse kinematics. It walks over your windows on every
monitor, your clicks go straight through it, and it never asks for anything. It just does spider things.

**[Install](#install)** · **[What it does](#what-it-does)** · **[What you can do to it](#what-you-can-do-to-it)** ·
**[RAM and CPU](#ram-and-cpu)** · **[Read this first](#read-this-first)**

## What it does

### Hides in File Explorer

It presses `Win+E`, squeezes into the window, looks for flies in your folders, then stretches one leg to
the minimize button, barely reaches it and minimizes the window **with itself inside**. While hidden, it
peeks out from behind the taskbar. After a while it comes back, climbs out and closes the window.

![The spider climbs into File Explorer and minimizes itself](docs/gifs/explorer.gif)

Click it on the taskbar, restore the window or shake the window to chase it out.

### Uses PowerShell

It opens a real PowerShell window, steals the minimize button, types commands leg by leg (with typos, Tab
and Backspace) and then eats the output, letter by letter.

![The spider types in PowerShell and eats the output](docs/gifs/powershell.gif)

### Orders a second spider

It arrives in its own box. They get along for a while. Then they don't.

![Two spiders fight and one is thrown in the bin](docs/gifs/rival.gif)

### And more

| | |
|:---:|:---:|
| ![](docs/gifs/fly.gif)<br>**Hunts flies**: stalks, pounces, wraps, eats | ![](docs/gifs/eggs.gif)<br>**Lays an egg sac** that hatches seven tiny spiders |
| ![](docs/gifs/mouse.gif)<br>**Steals your cursor** when you annoy it, and throws it | ![](docs/gifs/thread.gif)<br>**Swings on a thread** right above your cursor |
| ![](docs/gifs/dance.gif)<br>**Dances** when music is playing | ![](docs/gifs/molt.gif)<br>**Molts** and leaves its old skin on your desktop |

It also:

- sits on top of your windows, rides along when you drag them and falls off when you close them
- spins a huge web in the far corner if you leave the mouse alone for 6 minutes, and sleeps in it
- brings popcorn when you watch a video
- steals the last letter you typed and eats it
- bites the cursor, which then limps away on its own for 5 seconds
- ties the cursor up in a corner (shake the mouse to break free)
- opens its own private browser window and reads about spiders on Wikipedia
- avoids the monitor you are working on, because it is afraid of people
- keeps a diary

## What you can do to it

![Petting the spider makes it follow the cursor](docs/gifs/pet.gif)

| Action | How |
|---|---|
| Annoy it | Click it |
| Pet it | Rub the cursor over it without clicking. It will follow you around |
| Feed it a file | Right-click a file > **Feed spider**. The file goes to the Recycle Bin |
| Save the file | Grab the file while it eats and pull hard |
| Release a fly | Right-click the desktop > **Release a fly**. You can also swat it |
| Catch it | Right-click the desktop > **Put out a spider box**, click the spider until it is tired, drag it in |
| Cage it | Right-click the desktop > **Put out a spider cage**, drag it in |
| Draw a wall | Hold `Ctrl+Alt` and drag. `Ctrl+Alt` + right-click erases all walls |
| Quit | `Esc` |

On Windows 11 the menu entries are under **Show more options**. They disappear when the spider quits.

## Install

You need Windows 10 or 11 and [Python](https://www.python.org/downloads/) **3.10 to 3.13**. Python 3.14 does not
work yet, because pygame 2.6.1 does not install on it. Built and tested on Windows 11 with Python 3.12.

**The easy way:** download this repository (**Code > Download ZIP**), unpack it and double-click `start.bat`.
It installs pygame the first time and starts the spider.

**From a terminal**, in the folder with the files:

```powershell
pip install -r requirements.txt
python spider.py
```

| Option | What it does |
|---|---|
| `python spider.py` | The spider on your desktop |
| `python spider.py --gentle` | No letter stealing and no biting. It still grabs the cursor if you make it angry |
| `python spider.py --window` | Demo in a normal window. Nothing touches your desktop |

**Uninstall:** press `Esc`, delete the folder, and delete `%LOCALAPPDATA%\SpiderFromBox` (the diary and the
spider's browser profile).

## RAM and CPU

| | |
|---|---:|
| The spider | **about 97 MB** of RAM |
| Extra helper, only while PowerShell is open | +17 MB |
| CPU | about 10% of one core (0.6% of a 16-thread CPU) |

Measured with Windows' own counters (working set) on Windows 11 with two 1920x1080 monitors. It was sampled every few
seconds for 7 minutes while it walked around, used PowerShell and File Explorer and hunted flies, with cursor stealing
and the browser turned off. Memory stayed flat the whole time.

The windows the spider opens (PowerShell, File Explorer, the browser) use their own memory on top of that until it
closes them.

## Read this first

This is a prank toy that really touches your desktop. Nothing is uploaded, but you should know what it does:

- **Mouse and keyboard hooks.** It needs them to notice clicks on the spider and to block typing inside the
  windows it opened. Keystrokes are never written to disk. Only the last letter is kept in memory, so it can be stolen.
- **Letter stealing presses a real Backspace** in the window you are typing in. That could be a password field.
  Use `--gentle` if you don't want that.
- **It takes your cursor** for a few seconds when it is angry. `Esc` always quits and gives the mouse back.
- **PowerShell commands are real.** The built-in ones only print text. It also creates its own small
  `spider.txt` on your desktop and eats it, and writes its diary.
- **Files you feed it go to the Recycle Bin**, so you can restore them.
- **The browser** runs in private mode with its own separate profile and only opens Wikipedia. That is the only
  thing that uses the internet.
- **Music detection** reads only the volume level of your speakers. It records nothing.
- **Your own windows are never closed or changed.** It only manages the ones it opened.

Your antivirus may dislike a Python script that uses global hooks. The whole source is in [`pajak.py`](pajak.py)
if you want to check it. Comments and names in the code are in Polish (*pająk* means spider).

## Credits

- Box art: ["Isometric Box"](https://opengameart.org/content/isometric-box) by Copperbadge,
  [CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- Built with [pygame](https://www.pygame.org/) and a lot of Windows API calls through `ctypes`

The GIFs were recorded in demo mode (`--window`), with a drawn taskbar and cursor added. On a real desktop the
spider uses your real File Explorer, PowerShell and cursor.
