package dev.peanuts.lab;

import android.app.Activity;
import android.app.AlertDialog;
import android.widget.Toast;

import java.io.File;
import java.io.IOException;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;

import dev.peanuts.PeanutsPrefs;
import dev.peanuts.build.BuildListener;
import dev.peanuts.build.BuildPipeline;
import dev.peanuts.build.BuildRequest;

/**
 * SASHIMI LAB: "Try it" and "Forget" for a game with no profile in this app (LAB-DESIGN.md). start() queues the same build job a normal Build queues
 * (BuildPipeline.start, as Library.queuePrepare does), after writing lab.tsv, which makes the job experimental: PackService sees the title's folder
 * (Experimental.dir) and runs the survey first.
 */
public final class LabBuild {
    private LabBuild() {}

    /** Queues the experimental build of the game at dump (its game file). Shows a short plain sentence when it cannot start. */
    public static void start(Activity a, String titleId, String name, File dump) { start(a, titleId, name, dump, null, null); }

    /** The same, for a game a game folder holds (GameSheet): its base file, its newest update and its DLC, as a normal build takes them (null: none) */
    public static void start(Activity a, String titleId, String name, File base, File update, java.util.List<File> dlcs) {
        File dump = base;
        String id = titleId.toUpperCase(Locale.ROOT);
        String shown = name == null || name.isEmpty() ? id : name;
        if (!PeanutsPrefs.hasKeys(a)) { Toast.makeText(a, "Add your keys first in Settings › Console, then try it.", Toast.LENGTH_LONG).show(); return; }
        if (!PeanutsPrefs.hasFonts(a)) { Toast.makeText(a, "Add your firmware first in Settings › Console, then try it.", Toast.LENGTH_LONG).show(); return; }
        // A title that already has a provisional profile keeps it (a second Try goes on with it); only a new one is marked pending
        if (!Experimental.has(id)) {
            try {
                Map<String, String> lab = new LinkedHashMap<>();
                lab.put(Experimental.K_STATE, "pending");   // the survey (PackService) sets surveyed, then the finish ready
                lab.put(Experimental.K_NAME, shown);
                lab.put(Experimental.K_VERSION, "");   // unknown until the job identifies the dump
                Experimental.writeLab(id, lab);
            } catch (IOException e) {
                Toast.makeText(a, "The app could not start the try: " + e.getMessage(), Toast.LENGTH_LONG).show();
                return;
            }
        }
        BuildRequest r = new BuildRequest(id, shown, dump, update, dlcs, null, null);
        r.gameDir = PeanutsPrefs.homeFor(a, dump);
        r.buildDestination = PeanutsPrefs.chosenBuildDir(a, id);
        // "Try it" is the player's own choice (its dialog said what it is), so the untested-version stop is not asked again: buildAnyway
        int qid = BuildPipeline.start(a, r, true, new BuildListener() {
            @Override public void progress(String step, int percent, String detail) {}
            @Override public void done(boolean ok, String message, String code) {
                Toast.makeText(a, message, Toast.LENGTH_LONG).show();
            }
        });
        if (qid != 0) Toast.makeText(a, "Trying " + shown + ". It is a guess and can take a long time. Nothing leaves this phone.", Toast.LENGTH_LONG).show();
    }

    /** Asks, then removes the provisional profile of the game (the next Try starts again) and redraws the activity */
    public static void forget(Activity a, String titleId) {
        new AlertDialog.Builder(a)
                .setTitle("Forget the experimental profile?")
                .setMessage("The app removes what it guessed for this game. The game's files stay. Try it again to start over.")
                .setPositiveButton("Forget", (d, w) -> {
                    Experimental.forget(titleId);   // touches the folder: Profile.all re-reads the rows
                    a.recreate();
                })
                .setNegativeButton("Cancel", null)
                .show();
    }
}
