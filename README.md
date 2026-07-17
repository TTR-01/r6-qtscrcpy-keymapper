# R6 QtScrcpy Keymapper

A tkinter GUI for building [QtScrcpy](https://github.com/barry-ran/QtScrcpy) keymap JSON files for Rainbow Six Siege Mobile, by tapping each button on your phone.

## Features

- Guided checklist of R6 Mobile buttons (fire, ADS, leans, gadgets, drone controls, rappel, etc.) with sensible default key bindings
- Tap capture via `adb shell getevent` — tap the button on your phone and the position is recorded automatically
- Handles the portrait/landscape rotation of raw touch coordinates (selectable orientation)
- Set keys by simply pressing them (or clicking a mouse button) in a capture dialog — no admin privileges needed
- Output matches the format of QtScrcpy's official sample keymaps, including `switchMap` for UI screens
- Manual coordinate entry fallback, extra custom buttons, per-row redo

## Requirements

- Python 3 with tkinter (bundled with the official Windows installer)
- [Android platform-tools](https://developer.android.com/tools/releases/platform-tools) (`adb`) on your PATH, or set `ADB_PATH` at the top of the script
- USB debugging enabled on the phone; verify with `adb devices`

## Usage

1. Find your touch input device: run `adb shell getevent`, touch the screen, and note which `/dev/input/eventX` produces output. Enter it in the GUI's "Touch device" field.
2. Set your screen resolution (portrait width x height, e.g. 1080 x 2400) and game orientation.
3. Select a row, click **Capture Tap**, tap that button on your phone.
4. Double-click a row (or **Set Key**) to change its key binding.
5. **Save JSON**, copy the file into QtScrcpy's `keymap` folder, restart QtScrcpy, select the map in the dropdown, click the video window, and press `~`.

## Notes

- If captured raw values are far above your screen resolution, your touch panel uses a different raw range (often 0-4095); adjust the Screen W/H fields to that range.
- Contextual buttons (like rappel) only work while their prompt is on screen.
- Use at your own risk: playing mobile games with keyboard/mouse via emulation or mirroring tools may violate the game's terms of service and can result in account penalties.
