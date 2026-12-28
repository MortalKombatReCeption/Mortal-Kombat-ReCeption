# Mortal Kombat: ReCeption W/ Modding Tools

A native PC static recomp of the Xbox version of **Mortal Kombat: Deception** (`default.xbe`, Title ID `4D570019`) for Linux
and Windows. A 32-bit host (`mkd_recomp`) runs the game's own Xbox code with replacements for the Xbox kernel,
Direct3D 8, RenderWare and audio; a 64-bit host (`mkd_pc`) draws with OpenGL, plays sound and movies (SDL2, FFmpeg)
and reads the controllers. A launcher, a fighter importer and two editors (D3KOMP character editor, arena editor)
come with it.

**No game files are included.** You need your own Xbox disc of MK: Deception; the launcher extracts it into
`orig/mkd/`. The importer and editors likewise read Deadly Alliance, Armageddon and the GameCube version from your own
discs.

> **AI Agent Disclosure**: Claude was used a lot in the assistance of this recomp. So expect overlooked bugs that I missed in the process.


## Quick Build & Deploy

| Program | Linux | Windows |
|---|---|---|
| Launcher + game | `MKDeception-x86_64.AppImage` | `Mortal Kombat ReCeption.exe` + `runtime\` |
| Character editor (D3KOMP) | `D3KOMP-Editor-x86_64.AppImage` | `D3KOMP Editor.exe` |
| Arena editor | `MKD-Arena-Editor-x86_64.AppImage` | `MKD Arena Editor.exe` |

### Linux (Ubuntu / Debian x86_64)

**One step**: from the repository folder run

```bash
./build_linux.sh --deps
```

`--deps` installs the build packages with apt.

The script builds the game, the launcher and both editors and packs them as AppImages into
`build/linux/`. (`--no-appimage` builds only the programs).
Copy the AppImages into your game folder and start `MKDeception-x86_64.AppImage`.

**Manually building**

1. Packages:

   ```bash
   sudo apt install clang lld cmake make pkg-config squashfs-tools libsdl2-dev libgtk-3-dev libavformat-dev libavcodec-dev libswscale-dev libswresample-dev libavutil-dev python3 python3-pil python3-numpy python3-pyside6.qtwidgets python3-pyside6.qtopenglwidgets python3-opengl
   ```

2. Game (`build/recomp/mkd_recomp`, `build/pc/mkd_pc`) and launcher (`build/launcher/mkd_launcher`):

   ```bash
   make -C src/recomp
   cmake -S src/pc -B build/pc -DCMAKE_C_COMPILER=clang && make -C build/pc -j4
   cmake -S src/launcher -B build/launcher -DCMAKE_C_COMPILER=clang && make -C build/launcher -j4
   ```

3. AppImages (portable, run on other distributions). The packer takes the AppImage runtime from any existing
   type-2 AppImage you have (`--runtime`); nothing is downloaded.

   - Launcher + game + fighter importer (build step 2 first):

     ```bash
     python3 tools/appimage/build_appimage.py --runtime <any type-2 AppImage> --out MKDeception-x86_64.AppImage
     ```

   - Character editor:

     ```bash
     python3 tools/editor/packaging/build_editor_appimage.py --runtime <any type-2 AppImage> --out D3KOMP-Editor-x86_64.AppImage
     ```

   - Arena editor:

     ```bash
     python3 tools/editor/packaging/build_editor_appimage.py --runtime <any type-2 AppImage> --app arena --out MKD-Arena-Editor-x86_64.AppImage
     ```

4. Deploy: copy the AppImages into your game folder and start `MKDeception-x86_64.AppImage` (it uses the folder it
   sits in). Without AppImages: copy `mkd_recomp`, `mkd_pc` and `mkd_launcher` into the game folder and start
   `./mkd_launcher` (`mkd_recomp` is 32-bit: `sudo apt install libc6-i386`). The editors also run straight from the
   source: `python3 tools/editor/app/mkd_editor.py`, `python3 tools/arena/app/mkd_arena_editor.py`.

### Windows 10 / 11 (64-bit)

**One step**: double-click `build_windows.bat` in the repository folder (or run it in a Command Prompt). It needs
nothing installed: with the `curl`, `tar` and `certutil` that come with Windows it

1. downloads llvm-mingw (clang), SDL2, FFmpeg, the GTK3 runtime (MSYS2 packages) and an embeddable Python with the
   editors' wheels (about 400 MB, 1.5 GB unpacked) into `build\win_deps\`,
2. checks every file against the SHA-256 listed in `tools\win\deps.txt` (exact pinned versions; a file that
   differs is deleted and the build stops before anything from it is unpacked or run),
3. builds the game, launcher, character editor and arena editor into `build\win\MKDeception\`,
4. deletes the downloads again (`build_windows.bat keep` keeps them for the next build).

Copy everything in `build\win\MKDeception\` into your game folder and start `Mortal Kombat ReCeption.exe`.

## Layout

| Folder | What |
|---|---|
| `src/recomp` | 32-bit Xbox code host (`mkd_recomp`), freestanding C + inline asm, `Makefile` |
| `src/pc` | 64-bit window / renderer / audio / input host (`mkd_pc`), CMake |
| `src/launcher` | GTK3 launcher (Play / Settings / Mods / Import), CMake |
| `build_windows.bat`, `build_linux.sh` | One-step builds (download + hash check + build + clean up) |
| `src/win`, `src/win_starter`, `*/win/` | Windows build scripts and starters (llvm-mingw); `tools/win/deps.txt` = pinned downloads with SHA-256 |
| `tools/` | Python mod tools: importers (`importer`, `mkda`, `mka`, `gc`), character editor (`editor`), arena editor (`arena`), packaging (`appimage`, `win`), test harness (`headless`) |
| `CLAUDE.md` | Developer notes: architecture, Xbox memory map, file formats, every fix with its reasons |

## Launcher

The launcher has four tabs:

- **Play**: shows whether the game files are in `orig/mkd/`. If they're missing, pick your Xbox ISO and press Extract.
  PLAY starts the game; the launcher hides while you play and comes back when the game closes. There's also a button
  that opens the bug reports folder.
- **Settings**: widescreen or 4:3, resolution, fullscreen (F11 or Alt+Enter toggles in game), skip intro movies,
  unlock NPCs, fatalities menu, custom arenas, and two modding tools: dump textures and log sounds.
- **Mods**: every mod in `mods/`, with on/off checkboxes, the mod's description, Move up / Move down for load order,
  and buttons to open the mods folder and the modding guide (`mods/MODDING.md`).
- **Import**: builds the extra fighters and arenas from your own MK: Deadly Alliance, MK: Armageddon and GameCube MK:
  Deception discs.

Settings are saved in `mkd_launcher.json` in the game folder. Environment variables you set by hand win over the file.

## Bug Reports

Every report is a folder under `bugreports/` in the game folder containing `report.txt` (registers and
stack of every game thread, key game globals), `memory.bin` (game memory
snapshot, ~55 MB), `screenshot.bmp`, `log.txt` (console tail), `pc_info.txt` and a copy of
`save/` so the exact Konquest/profile state can be reproduced. 

- **F12**: manual report - press it when you see a bug.
- **Crash**: written automatically; a message box shows the folder.
- **Freeze**: if no frame arrives for 20s a `hang` report is written.
- The whole console output is always kept in `bugreports/last_run.log` (rotated at 64 MB).

## Version Exclusive Characters
| GORO | SHAO KAHN | KHAMELEON |
|---|---|---|
| <img width="717" height="592" alt="GORO" src="https://github.com/user-attachments/assets/75196497-b186-4e63-9d7b-a3e560f1d71e" /> | <img width="717" height="592" alt="Shao Kahn" src="https://github.com/user-attachments/assets/ba2c941b-a658-4b8b-9668-4f7d0c2b2257" /> | <img width="717" height="592" alt="Khameleon" src="https://github.com/user-attachments/assets/48d1a730-455d-4030-9a3c-63c9f5cff7a6" /> |

## Armageddon Style Kreate-A-Fighter
<img width="480" height="270" alt="KAF" src="https://github.com/user-attachments/assets/c7964804-c547-49bf-818a-04b04285cbe1" />

## Deadly Alliance w/ Fatalities and Armageddon Characters
<img width="480" height="270" alt="image" src="https://github.com/user-attachments/assets/bce951d7-29d8-4427-86e1-4c086f3be697" />

## Display (GAME OPTIONS > DISPLAY)

The GAME OPTIONS submenu has a DISPLAY row under AUDIO with three settings, applied at once:

- **ASPECT RATIO** — 16:9 or the original 4:3 (shown with black bars at the sides in a wide window or screen).
- **RESOLUTION** — 16:9: 1280x720, 1366x768, 1600x900, 1920x1080; 4:3: 800x600, 960x720, 1024x768, 1280x960, 1440x1080.
- **SCREEN MODE** — WINDOWED or FULLSCREEN (F11 / Alt+Enter switch too).

They are the same settings as the launcher's Settings tab (Widescreen, Resolution, Fullscreen): both are saved in
`mkd_launcher.json`, so a change in one shows in the other.

## Fatalities Menu (GAME OPTIONS > GAMEPLAY)

**FATALITIES MENU** (`OFF / ON`), adds each fighter's fatality inputs to the pause menu's move list.
Same setting as the launcher's "Fatalities Menu".

## Extras (GAME OPTIONS > EXTRAS)

The last GAME OPTIONS row, under CHEATS. Three OFF / ON settings, switched at once and shared with the launcher
(`mkd_launcher.json`, the launcher's Settings tab re-reads them when its window gets focus):

- **DUMP TEXTURES** (`dump_textures`) — saves every new texture to `dump/textures/` as PNG (textures already loaded
  are only saved once the game loads them again).
- **SKIP INTRO** (`skip_intro`) — skips the logos and opening movie at the next start.
- **LOG SOUNDS** (`log_audio`) — writes each sound's bank and sample number to `bugreports/last_run.log`.

## Cheats (GAME OPTIONS > CHEATS)

The main menu's GAME OPTIONS submenu has a CHEATS row under CONTROLLER. It opens a page like GAMEPLAY with these
settings (NO / YES, changed with left / right, applied at once and saved in `mkd_cheats.ini` in the game folder):

- **UNLOCK EVERYTHING** — every fighter, alternate costume, arena, Puzzle / Chess fighter and stage, ending / bio and Krypt /
  Kontent item, for as long as it is on. Nothing is written into your profile, so NO goes back to what you have earned.
- **UNLOCK NPCS** — Onaga, Monster, Ghost, young Shujinko and the hidden Deadly Alliance fighters on the extra
  character-select pages (right stick / Tab). Same setting as the launcher's "Unlock NPCs".
- **AUTO FATALITIES** — human match winners perform Fatality 1 or Fatality 2 from any distance during
  `"FINISH HIM! / FINISH HER!"` (hold `LT`/`Q` to force Fatality 1, `RT`/`E` to force Fatality 2, or let it alternate).
