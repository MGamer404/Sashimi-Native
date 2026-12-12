# Sashimi Native

My personal version of [Peanuts Native](https://github.com/igawa6/peanuts-native), with a few extras. Each new release of the original is patched and published here automatically, with the same version number.

## What's added

* **50 and 55 fps** frame limits. Games that have their own fixed list of limits keep it.
* **Shortcuts for other apps:** game frontends and launchers can list your games and add them.

## Download

Get a file from the [Releases page](../../releases/latest).

| File ends in | 50/55 fps | Shortcuts |
|---|:---:|:---:|
| `-standard.apk` | ✅ | ✅ |
| `-fps-only.apk` | ✅ | |
| `-shortcut-picker-only.apk` | | ✅ |

Take **standard** unless something in it is broken.

* It installs next to the original app, with its own games and saves.
* The three versions install over each other and keep your saves.
* The in-app updater gets updates from this page, for the version you have.
* Setting up a game for the first time needs internet, as in the original.

## How it works

Every 3 hours GitHub checks for a new release of the original. When there is one, it builds the three versions, checks them and publishes them. Nothing needs to be done by hand.

This repository holds only the changes, not a copy of the app. **None of the original's files are edited.** The changes are attached from outside while the app is built:

* The official-release behaviour uses the original's own release switch.
* The shortcut screen is a separate file with its own entry, merged in by the build.
* 50/55 fps and the update address are plugged into the compiled app.

So the original can rewrite or rearrange its code without breaking anything here. A version only stops if something this relies on is renamed, removed or starts working differently.

## The backup method

If a version does not get through the usual way, the same build tries again with the earlier method (`backup/`), which edits the original's files. It publishes under the same file names, the release notes say so, and an issue is opened so the cause gets fixed. To use it on purpose, run the `sashimi` workflow by hand with **backup** ticked.

## If a build fails

Sometimes the original changes something this relies on. When neither method can cope:

* The versions that are affected are not published. The others are.
* An issue is opened here saying what happened.
* Fix it in `outside/`, then close the issue. The next check tries again.

## What's in this repository

| Folder or file | What it is |
|---|---|
| `outside/features/` | The changes and their tests, one folder each |
| `outside/sashimi.gradle`, `outside/Plug.java` | Attach them to the build |
| `outside/tests/`, `outside/checks.json` | Check what the built app does and holds |
| `variants.json` | Which changes go into which version |
| `backup/` | The backup method: patches, their tool and tests |
| `tools/` | Checks the built app |
| `.github/workflows/` | The automatic build, and a daily early warning about upcoming changes |

Signing needs the secrets `SASHIMI_KEYSTORE_B64` and `SASHIMI_KEY_PASS` and the variable `SASHIMI_CERT_SHA256`. Keep a backup of the key: without it, new versions can't install over old ones.

## Credits and licence

The app is the work of the [Peanuts Native](https://github.com/igawa6/peanuts-native) maintainer and contributors. The files in this repository are under the MIT licence (see `LICENSE`). The built apps are under GPL-3.0-or-later.
