# Mortal Kombat: ReCeption (`mkdecomp`)

A native PC recomp of the Xbox version of **Mortal Kombat: Deception** (`default.xbe`, Title ID `4D570019`) for Linux
and Windows. A 32-bit host (`mkd_recomp`) runs the game's own Xbox code with replacements for the Xbox kernel,
Direct3D 8, RenderWare and audio; a 64-bit host (`mkd_pc`) draws with OpenGL, plays sound and movies (SDL2, FFmpeg)
and reads the controllers. A launcher, a fighter importer and two editors (D3KOMP character editor, arena editor)
come with it.

**No game files are included.** You need your own Xbox disc of MK: Deception; the launcher extracts it into
`orig/mkd/`. The importer and editors likewise read Deadly Alliance, Armageddon and the GameCube version from your own
discs. Never commit anything from `orig/`, `save/`, `mods/` or `bugreports/` (see `.gitignore`).

> **AI Agents / Contributors**: Read **[CLAUDE.md](CLAUDE.md)** first for full architecture documentation, XBE memory
> addresses, NV2A shader constants, `.mbx`/`.msx` audio format specs, IPC rules, and safe testing guidelines.
> Modding: **[MODDING.md](MODDING.md)** (getting started) and **[MODDING_REFERENCE.md](MODDING_REFERENCE.md)** (every
> mod file format).

## Quick Build & Deploy

Everything is built with clang; run all commands from the repository folder. The result goes into a **game folder**
(any folder; the launcher extracts your disc into its `orig/mkd/`).

| What | Linux | Windows |
|---|---|---|
| Launcher + game | `MKDeception-x86_64.AppImage` | `Mortal Kombat ReCeption.exe` + `runtime\` |
| Character editor (D3KOMP) | `D3KOMP-Editor-x86_64.AppImage` | `D3KOMP Editor.exe` |
| Arena editor | `MKD-Arena-Editor-x86_64.AppImage` | `MKD Arena Editor.exe` |

### Linux (Ubuntu / Debian x86_64)

**One step**: from the repository folder run

```bash
./build_linux.sh --deps
```

`--deps` installs the build packages with apt first (asks for your sudo password; leave it out once they are
installed). The script builds the game, the launcher and both editors and packs them as AppImages into
`build/linux/`. The AppImage runtime it needs is downloaded from the pinned AppImage/type2-runtime release, checked
against its SHA-256 and deleted again afterwards (`--keep` keeps it, `--no-appimage` builds only the programs).
Copy the AppImages into your game folder and start `MKDeception-x86_64.AppImage`.

**Manual build** (the same steps by hand):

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
4. deletes the downloads and the part builds again, so only `build\win\MKDeception\` is left (`build_windows.bat keep`
   keeps the downloads for the next build).

Copy everything in `build\win\MKDeception\` into your game folder and start `Mortal Kombat ReCeption.exe`.

**Manual build**: no Visual Studio and no Linux shell needed: **llvm-mingw** and `.bat` files. Put these downloads
into `third_party\win\` (or point the named variable at them; `tools\win\deps.txt` lists the exact files and
hashes the one-step build uses):

| What | Where | Unpack to (or set) |
|---|---|---|
| llvm-mingw, the `ucrt-x86_64` zip for Windows | github.com/mstorsjo/llvm-mingw (releases) | `third_party\win\llvm-mingw` (`LLVM_MINGW`) |
| SDL2 `SDL2-devel-2.x-mingw.tar.gz` | github.com/libsdl-org/SDL (releases, 2.x) | `third_party\win\sdl2` (`SDL2_WIN` = its `x86_64-w64-mingw32` folder) |
| FFmpeg `win64-lgpl-shared` (n8.1 or newer) | github.com/BtbN/FFmpeg-Builds (releases) | `third_party\win\ffmpeg` (`FFMPEG_WIN`) |
| GTK3 runtime (launcher) | MSYS2 (msys2.org), in the "MSYS2 UCRT64" shell: `pacman -S mingw-w64-ucrt-x86_64-gtk3 mingw-w64-ucrt-x86_64-librsvg` | `GTK3_WIN=C:\msys64\ucrt64` (or copy that folder to `third_party\win\gtk3\ucrt64`) |
| Python for the editors / importer: `python-3.12.x-embed-amd64.zip` + the `win_amd64` wheels of PySide6-Essentials, shiboken6, numpy, Pillow, and PyOpenGL | python.org/downloads/windows, pypi.org | all files into `third_party\win\dl\py` (not unpacked) |
| A normal Python 3 (runs the packaging script) | python.org | on `PATH` (`py` or `python`) |

The folders must end up like this: `third_party\win\llvm-mingw\bin\x86_64-w64-mingw32-clang.exe`,
`third_party\win\sdl2\x86_64-w64-mingw32\include\SDL2\SDL.h`, `third_party\win\ffmpeg\include\libavcodec\`.

1. Build everything (game, launcher, character editor, arena editor) at once:

   ```bat
   tools\win\package_windows.bat
   ```

   Output `build\win\MKDeception\`: `Mortal Kombat ReCeption.exe` (launcher), `D3KOMP Editor.exe` (character editor),
   `MKD Arena Editor.exe` (arena editor) and `runtime\` with everything else.

2. Or part by part:

   ```bat
   src\recomp\win\build_win.bat
   src\pc\win\build_win.bat
   src\launcher\win\build_win.bat
   src\win_starter\build_win.bat
   py -3 tools\win\package_tools.py
   ```

   (game host, game window, launcher, the three starter EXEs, editors + importer with their own Python). The game
   alone needs only the first two: `mkd_recomp.exe`, `mkd_recomp_core.dll`, `mkd_pc.exe` and the SDL2 / FFmpeg DLLs
   side by side, started with `mkd_pc.exe --recomp`.

3. Deploy: copy the contents of `build\win\MKDeception\` into your game folder and start
   `Mortal Kombat ReCeption.exe`.

The whole Windows package can also be built on Linux (llvm-mingw for Linux, the MSYS2 GTK3 packages listed in
`tools/win/msys_list.txt` unpacked to `third_party/win/gtk3`): `tools/win/package_windows.sh`. Each part has its own
`build.sh` next to its `build_win.bat`.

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

## Bug Reports (crashes, freezes, F12)

Every report is a folder under `bugreports/` in the game folder containing `report.txt` (registers and
stack of every game thread, recently opened files, key game globals), `memory.bin` (game memory
snapshot, ~55 MB, zips well), `screenshot.bmp`, `log.txt` (console tail), `pc_info.txt` and a copy of
`save/` so the exact Konquest/profile state can be reproduced.

- **F12** (or `kill -USR1 <mkd_pc pid>`): manual report - press it when you see a bug.
- **Crash**: written automatically; a message box shows the folder.
- **Freeze**: if no frame arrives for 20 s (outside movies) a `hang` report is written once.
- The whole console output is always kept in `bugreports/last_run.log` (rotated at 64 MB).
- Inspect snapshots with `tools/bugreport/mkdmem.py memory.bin regions|hex|u32|f32|str|chase|find|extract`.

## Useful Environment Variables

| Variable | Effect |
|---|---|
| `MKD_HEADLESS=1` | Hidden window + dummy SDL audio driver for non-intrusive automated testing |
| `MKD_NO_FPS_CAP=1` | Disables VSync and 60 Hz frame pacing |
| `MKD_SKIP_SFD=1` | Auto-skips `.sfd` FMV video playback |
| `MKD_AUDIO_LOG=1` | Logs `.mbx`/`.msx` bank loading, cues, envelopes, and voice activity to `stderr` |
| `MKD_LOAD_LOG=1` | Logs frames slower than 250 ms with file I/O stats (loading stalls) |
| `MKD_PROF=1` | Sampling profiler + wait histogram + main-thread stall watchdog (use with `MKD_LOAD_LOG=1`) |
| `MKD_COLL_LOG=1` | Logs stage-collision (death trap / wall) callback events |
| `MKD_TEST_CRASH=<frame>` / `MKD_TEST_HANG=<frame>` | Test aids: deliberately crash / freeze the game thread at that frame |
| `MKD_BUGREPORT_AT=<frame>` | Test aid: request a manual bug report at that frame |
| `MKD_NO_HANG_REPORT=1` | Disable the 20 s freeze watchdog report |
| `MKD_DBG_P2HP=1` | Test aid: keeps Player 2 at near-zero health so rounds end in one hit |

## Display (GAME OPTIONS > DISPLAY)

The GAME OPTIONS submenu has a DISPLAY row under AUDIO with three settings, applied at once:

- **ASPECT RATIO** — 16:9 or the original 4:3 (shown with black bars at the sides in a wide window or screen).
- **RESOLUTION** — 16:9: 1280x720, 1366x768, 1600x900, 1920x1080; 4:3: 800x600, 960x720, 1024x768, 1280x960, 1440x1080.
- **SCREEN MODE** — WINDOWED or FULLSCREEN (F11 / Alt+Enter switch too).

They are the same settings as the launcher's Settings tab (Widescreen, Resolution, Fullscreen): both are saved in
`mkd_launcher.json`, so a change in one shows in the other.

## Fatalities Menu (GAME OPTIONS > GAMEPLAY)

The last GAMEPLAY row, FATALITIES MENU (OFF / ON), adds each fighter's fatality inputs to the pause menu's move list.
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

`F1` / `F2` on the keyboard switch Unlock Everything / Auto Fatalities for the current session (quick test keys, not
saved). The cheats are isolated in `src/recomp/debug_cheats.c` / `debug_cheats.h` (`MKD_ENABLE_DEBUG_CHEATS`).
