# Adding a new game with Sashimi Lab

This guide is for contributors who want to get a Switch game running that the app does not support yet, and for the AI agent each contributor works with.
Part 1 is what you do on your phone. Part 2 is written for your agent: give it this file and the logs, and it does the technical work.

Sashimi Lab is the experimental build of Sashimi Native (branch `sashimi-lab` of [MGamer404/Sashimi-Native](https://github.com/MGamer404/Sashimi-Native)).
It installs beside the normal app, as "Sashimi Lab", and has a **Try it (experimental)** button: the phone reads the game, guesses its settings
and builds it, with no PC and no ready-made profile.

## How it works, in short

1. **Try it**: the phone surveys the game (is it 64-bit, which code modules it has, how much memory it asks for) and writes a provisional profile.
2. **The build**: the same steps as for a supported game: import the files, convert the game's code, find and convert its shaders, pack it.
3. **When a step stops**: the app does not guess past something it does not know. It stops and writes a log. Your agent reads the log, teaches the app the
   missing piece, and you send that fix to this repository. Every fix stays in the app, so the next game with the same thing gets past it with no work.

Most stops are one of a few kinds (Part 2 lists them). A game with several unknown things needs several rounds: try, read the log, fix, build, try again.

---

# Part 1: on your phone

### What you need

- An Android phone the normal app runs on.
- Your own keys (`prod.keys`) and firmware, and your own dump of the game: the base game, plus its update if you have one.
  Nothing from a game is ever shared: not in logs you post, not in fixes, not in this repository.
- A GitHub account if you will send fixes.

### 1. Install Sashimi Lab

Download `SashimiNative-<version>-lab.apk` from the newest **Sashimi Lab** release on the
[releases page](https://github.com/MGamer404/Sashimi-Native/releases) (tags start with `lab-`) and install it. It does not replace Sashimi or Peanuts
Native; your other apps and their games stay as they are.

Then in Sashimi Lab: **Settings › Console**, add your keys and your firmware.

### 2. Add the game

Use a game folder: **Settings › Library › Folders › Add folder**, and pick the folder with the game's files (`.nsp`, `.xci`, `.nsz`, `.xcz`).
Keep the update file in the same folder: the app takes the newest update it finds, and any DLC. (The library's **Add game** button also lists the game,
but Try it has been tested from a game folder only.)

A game the app has no profile for shows a **NO SUPPORT** tape on its cover, in the **Not Supported Yet** group.

### 3. Tap Try it

Open the game and tap the **Build** tile. Under "This app version does not include ..." tap **Try it (experimental)**. The build appears under
**Building**. The first build of a game can take a long time.

### 4. If the build stops

The card says **Build stopped**. Tap **Share log**: it saves a file named `build-log-<title ID>-<date>-<...>.zip`. Give that zip to your agent with this
guide (Part 2). Tap **Retry** after a fix only once you have installed the new APK with the fix.

If the card says the game cannot be tried (a 32-bit game, no code, no shaders), the app cannot run that game: the reason is in the sentence.

### 5. If the game builds but crashes or misbehaves

Play until the problem, then on the game's page open **Help › Share log**: it saves the newest log of a run (`<title ID>-<date>.log`). Give it to your agent,
with a sentence on what you did when it happened ("crashed when I started single player", "black screen after the logo").

### 6. Start over

Once a game has been tried, its page has **Forget experimental profile** near the bottom (beside **Remove from list**). It removes what the phone
guessed for this game; the game's files stay. Try it then starts from the survey again.

### 7. Before you post a log anywhere public

The logs hold your folder names (`/storage/emulated/0/...`) and your phone's model. Have your agent remove anything personal before you paste a log into an
issue or a pull request. Never attach game files, keys or firmware.

---

# Part 2: for the AI agent

You are helping a contributor get a game running on Sashimi Lab. You receive a build log zip, a game log, or both. Your job: find which step stopped and why,
make the smallest general fix in this repository, test it, and prepare a pull request to the `sashimi-lab` branch of `MGamer404/Sashimi-Native`.

## Read these first

- `CLAUDE.md` and `peanuts/docs/AGENTS.md`: the project's rules. They apply to every change.
- `sashimi/LAB-DESIGN.md`: how Try it works (the survey, the provisional profile, the finish).
- This file.

## Rules that matter most here

- **Fix the pattern, not the game.** An experimental game has no `dm/games/<ID>/` folder and no `patches.py`: its profile lives on the phone. A fix goes into
  the tools or the host, where it serves every game with the same pattern.
- **Change nothing for the supported games.** Add a new recognizer or fallback *after* every existing one (the existing ones keep their results), or behind a
  condition only the new case meets. Say in the commit why the supported games are unaffected.
- **Never edit the shader chain files** (`dmsh_*`, `vk_android_*`): they define the shader library version every pack is made for.
- **Mark your change** with a `SASHIMI LAB:` comment naming the game, the address and the form, as the existing ones do
  (see `base_copy_load` in `dm/tools/patch_nso.py` and `ao_at` in `dm/host/hle_audio.c`).
- **Add a test** built from the real instructions or values in the log, in the matching `dm/tools/tests/test_*.py` or `peanuts/tests/test_*.py`, with
  cases that must be refused as well as the one that must pass.
- **No AI attribution** in commits or pull requests (no co-author or "generated with" lines), **no private data** (no personal paths, names or e-mail
  addresses): `peanuts/scripts/check-publish.sh` fails the change otherwise.
- **No game content** in the repository, tests or pull requests: no code bytes beyond the few instructions a test needs, no assets, no keys.

## The build log zip

```
build/<ID>.log                      the build from start to end: inputs found, import, each step's start and end, the error the card shows
job/<ID>-work/job.json              the step that stopped ("step"), the card's sentence ("error"), the detail ("error_detail")
job/<ID>-work/logs/identify.log     the job's first step
job/<ID>-work/logs/lab.log          the survey: the provisional profile and its guesses (modules, memory)
job/<ID>-work/logs/rewrite.log      converting the game's code (dm/tools/patch_nso.py); a Python traceback when it stops
job/<ID>-work/logs/split.log        finding the shaders in the game's files (dm/gfx/tools/shader_split.py)
job/<ID>-work/logs/shaders.log      converting the shaders (dm/peanuts/reuse/shader_reuse.py)
job/<ID>-work/logs/pack.log         packing
summary.txt, logcat.txt             the app's summary and Android's log around the build
```

Start with `job.json` (`step`, `error_detail`), then the log of that step. The steps run in this order: identify (with the survey for an experimental game),
rewrite, split, shaders, pack, then the finish (`scripts/lab_profile.py finish`), which writes the profile again with the split's tables.

## The game log

A `.log` of one run. Lines from the host start with `[dm]`, from the launcher with `[nxlaunch]`. Find `FATAL` and `CRASH`: the line before the crash names
the reason, and `bt:` lists the game's call stack as `main+0x...` offsets. `[movie]`, `audio #N`, `[vk]` and `fs` lines show what the game was doing.
The version it ran is in `game versions: update <n>; runs <n>` (the title version: 65536 per update, so 327680 is the fifth update).

## The stops met so far, and where they are fixed

| What the log says | What it means | Where to fix |
|---|---|---|
| `This app version is missing a file it needs ... No generic host profile` | the rewrite needs `profile.bin`; the survey writes it | `scripts/lab_profile.py` (`write_profile_bin`); fixed |
| `This app version has no build kit for <game>` | a remote APK fetches each supported game's kit; a tried game has none | `dev.peanuts.build.Kits` (`lab()`); fixed |
| `AssertionError: jump table <addr>` in `rewrite.log` | `patch_nso.py` met a jump table (`br x18`) in a form it does not know; the log prints the instructions around it (`jump_context`) | a new recognizer in `dm/tools/patch_nso.py`, tried after the others in `analyse_fn`; a test in `dm/tools/tests/test_jump_copies.py` (see `BaseCopyLoad`) |
| `FATAL <object> ... was not created by the host` in a game log | the game used an SDK object the host never saw opened | the HLE file of that SDK part in `dm/host/hle_*.c` (see `ao_at` in `hle_audio.c`) |
| a crash in `sdk+0x...` after a call the host does not intercept | an SDK function the host has no HLE for, reaching a service the host never made | a `HLE_FORCE(...)` hook in the matching `dm/host/hle_*.c`, as the existing hooks name their game and SDK version |
| the survey's verdict `32bit`, `no-code` or `no-shaders` | the app cannot run this game | nothing: say so to the contributor |

When a stop is new, look for how the project handled the nearest case: `git log -S'<a word from the error>'`, and the comments in the code, which name
the game each form came from.

## Testing the fix

- Run the test you added and the test file it is in, e.g. `python dm/tools/tests/test_jump_copies.py` or `python peanuts/tests/test_lab_profile.py`.
- The branch's workflow (`.github/workflows/sashimi-lab.yml`) builds the APK and runs every test of the project. It fails only on a test this branch makes
  fail: `peanuts/tests` are compared with the official release, the tool tests with the commit holding Sashimi's own changes.
- To try the fix on the phone, run that workflow in your own fork. The signing job needs your own test key there: the secrets `SASHIMI_KEYSTORE_B64` (the
  keystore, base64) and `SASHIMI_KEY_PASS`, and the variable `SASHIMI_CERT_SHA256` (your certificate's SHA-256). An APK signed with your key cannot
  update one signed with the maintainer's: uninstall Sashimi Lab first, or keep yours for testing only.
- Then on the phone: install, **Retry** the build (a code-conversion fix) or start the game again (a host fix: the host is in the app, the game needs no
  new build). Repeat until the next stop, or until the game plays.

## The pull request

One fix per pull request, to the `sashimi-lab` branch. In it:

- the game, its title ID and the update it ran (e.g. `Torchlight 2, 010090400D366000, update 327680`);
- the stop, with the few log lines that show it (personal paths removed);
- what the fix accepts, what it still refuses, and why the supported games are unaffected;
- the test you added, and what the game did on the phone with the fix (gets past the step / reaches the menu / plays).

## Known limits

- A provisional profile is a guess. A game can build and still misbehave (Torchlight 2's intro cinematic does). Note such issues in the pull request rather
  than chasing every one.
- Each game update has its own code. A fix found on one update usually carries over; the profile on the phone is made for the version that was built.
- There is not yet a way to turn a phone's provisional profile into a ready-made one in the repository.
