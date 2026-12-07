# Sashimi Lab: "Try a new game"

A game whose title ID has no profile in this app can be tried anyway. The phone makes a provisional profile from the game's
own files (the same guesses the PC tools make: `dm/games/profile_guess.py`), builds the game with it, and lists it as
**Experimental**. Nothing is downloaded for it and nothing leaves the phone.

## Where things are

| Piece | File |
|---|---|
| The provisional profiles on the phone (folder layout, `lab.tsv` states and verdicts, `row.tsv`) | `android/app/src/main/java/dev/peanuts/lab/Experimental.java` |
| Making and finishing a provisional profile (Python, run in the app's own Python, never as a subprocess) | `scripts/lab_profile.py` |
| Starting a "Try it" build | `android/app/src/main/java/dev/peanuts/lab/LabBuild.java` |
| The launcher's game list with the provisional rows | `Profile.all()` (`Experimental.rows()`, re-read when `Experimental.generation()` changes; `Profile.reset()`) |
| The build on the phone | `PackService` (the `ondevice` source set) |
| Playing | `GenericProfile.envLines` (profile.bin and the pairs from the provisional folder), `Native.load` |

## The flow

1. **Add.** A game with no profile is listed with its own name and icon as "Not supported yet", as before. Its page offers
   **Try it (experimental)**.
2. **Try it.** A dialog says what this is (a guess, it may not start, it can take a long time, nothing leaves the phone).
   Then `LabBuild.start` queues the normal build job for the game, marked experimental.
3. **Survey** (first step of an experimental job whose title has no provisional profile yet):
   `scripts/lab_profile.py survey <dump> <version> <experimental root> <TITLE ID> <name>` writes `game.tsv`, empty shader
   tables, `row.tsv` (no shader count yet) and `lab.tsv` (`state surveyed`, `verdict ok`), or `lab.tsv` with another verdict
   and a sentence for the player (`why`): a 32-bit game, no code, or an error. A verdict other than ok ends the job with
   that sentence.
4. **Rewrite, split, shaders, pack**, as for any game, with `DM_GAMES_DIR` set to the experimental root so every Python tool
   finds the provisional profile through `dm/games/game.py`. For an experimental title the job does not fetch a build kit,
   the split scans every file (no targeted split) and its tables are not compared with the profile's; instead, right after
   the split, `scripts/lab_profile.py finish <experimental root> <TITLE ID> <split dir>` copies the split's tables into the
   provisional profile, writes `row.tsv` with the shader count, writes `profile.bin` and sets `state ready`
   (or `state failed`, `verdict no-shaders` when the split found none, with its sentence).
5. **Play.** `GenericProfile` takes `profile.bin` and the shader pairs from the provisional folder; there is no prewarm seed
   and no programs file. The tile and the page say **Experimental**.
6. **Forget.** The page can remove the provisional profile (`Experimental.forget`), so the next Try starts again.

## Limits (said in the app, in plain words)

- The guesses are what the PC tools would write before a developer checks them. Some games start with them (the developers'
  notes say so for Celeste and Stardew Valley); many need a person to change settings or code.
- No prewarm data: the first minutes of a new game stutter more.
- The memory check the developers run on a Mac is not run: the memory settings stay the guess.
- A game that keeps its shaders in a format the split cannot read gets no shaders and cannot be tried yet.
