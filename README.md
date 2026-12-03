# Sashimi Native

A personal patcher for [Peanuts Native](https://github.com/igawa6/peanuts-native). This repository holds **no copy of the app**. It holds small patches and a workflow that, every 3 hours:

1. looks for a new upstream release,
2. downloads exactly that release's source,
3. applies the patches in `patches/`,
4. builds the APK, signs it with our own key and publishes it on this repository's Releases page.

The app installs beside the original (`dev.nxnative.android.sashimi`) and keeps its own data.

## Patches

| Patch | What |
|---|---|
| `fps-limits-50-55` | Adds 50 and 55 fps to the frame limit list (per-game Frame rate cap and the in-game side panel) |
| `updater-own-repo` | The in-app updater checks this repository's releases instead of the original's. Releases here use the same tag as upstream (`v0.1.10-1`) because the updater only understands that form |

Each patch is its own folder with a `patch.json`: exact snippets to find and what to put there. Patches never share code, so any one can be dropped without affecting the others. `variants.json` says which patches go into which APK.

## How it avoids conflicts

* Snippets, not line numbers or diffs, so unrelated upstream changes never matter.
* Every snippet must exist exactly once. All edits are checked in memory first, and **nothing is written unless all of them fit**.
* If upstream already has the feature, the patch is skipped and the release notes say so.
* If upstream changed code a patch edits, the build stops, nothing is published, and one issue is opened. The workflow does not retry that version until the issue is closed.

## One-time setup (done by hand once)

* Repository secrets `SASHIMI_KEYSTORE_B64` (the signing keystore, base64) and `SASHIMI_KEY_PASS` (its password, used for store and key, alias `sashimi`).
* Actions enabled for this repository. Back up the keystore: with a different key, new versions cannot be installed over old ones.

## The three versions

| File | Patches |
|---|---|
| `SashimiNative-<ver>-standard.apk` | updater + 50/55 fps + shortcut picker |
| `SashimiNative-<ver>-fps-only.apk` | updater + 50/55 fps |
| `SashimiNative-<ver>-shortcut-picker-only.apk` | updater + shortcut picker |

Same app id, same version code and same signing key: any of them installs over any other and keeps your saves. Each is built in its own job, so a patch that stops fitting only stops the versions that contain it. The in-app updater of each version offers the same version.

## What is in every version

Besides its own changes, every APK points the updater here and behaves like the official release (`like-the-release`: not debuggable, no remote control from other apps unless you switch it on, no `-dev` label). The shader prewarm data is taken from the official APK of the same release, as upstream's own instructions describe. Game data comes the way the official release gets it: if that downloads each game's data when it is set up, so does ours, from the maintainer's own download list, and the build checks that ours names exactly the same files.

## Safety checks

* `assumes`: code a patch depends on but does not edit (for example the exported launch entry the shortcut points at). If it changes, that version is stopped, because it would still compile but no longer work.
* `scan`: counts of things like frame-rate lists. A new copy upstream means a patch may be incomplete, so that version is stopped.
* `_baseline.json`: what the build itself needs (flags, scripts, the app id).
* After the build: the finished APK is opened and checked (what must be in it, and what must **not** be in it, per version), and the Java test of the fps patch runs on the patched source.
* The build job has no secrets and a read-only token; signing is a separate job that never runs upstream code.
* `check.yml` runs daily against upstream's `main` and `dev` and opens a heads-up issue before a release would break anything.
* Retrying: a failed version opens one issue and the schedule waits until you close it (or run the workflow by hand with **force**).

## Tests

```
python tests/test_patch.py --upstream <folder with the upstream source>
```

## Licence

MIT for the patcher (see LICENSE). The APK it produces contains GPL-3.0-or-later code, see the release notes.
