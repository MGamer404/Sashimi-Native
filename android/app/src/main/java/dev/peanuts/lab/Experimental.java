package dev.peanuts.lab;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * SASHIMI LAB: "Try a new game". A game with no profile in this app gets a provisional one made on the phone, kept in the app's own storage:
 *
 * <pre>
 *   files/peanuts/experimental/                the folder DM_GAMES_DIR names for the Python tools (dm/games/game.py find_dir: &lt;dir&gt;/&lt;title ID&gt;/game.tsv)
 *   files/peanuts/experimental/.generation     touched after every change, so every process of the app re-reads the rows (Profile.all)
 *   files/peanuts/experimental/&lt;TITLE ID&gt;/
 *       game.tsv + the shader tables           the provisional profile (scripts/lab_profile.py survey; the split's tables after the split: lab_profile.py finish)
 *       row.tsv                                one NX_PROFILES row as Profile.parse reads it (title ID, name, shader count, shader inputs, builds, ...)
 *       lab.tsv                                key TAB value lines: state, verdict, why, name, version (see the constants below)
 *       profile.bin                            the generic host's runtime profile (dm/peanuts/profile/gen_runtime_profile.py, lab_profile.py finish)
 * </pre>
 *
 * Plain Java (no android.* classes), so the launcher, the packer process and the JVM tests share one reading of the folder.
 */
public final class Experimental {
    private Experimental() {}

    public static final String DIR = "peanuts/experimental";
    public static final String ROW = "row.tsv", LAB = "lab.tsv", GAME = "game.tsv", PROFILE_BIN = "profile.bin", GENERATION = ".generation";

    /** lab.tsv keys */
    public static final String K_STATE = "state", K_VERDICT = "verdict", K_WHY = "why", K_NAME = "name", K_VERSION = "version";
    /** state values: surveyed (game.tsv written), split (the split's tables are in the profile), ready (profile.bin written: it can be built and played), failed */
    public static final String S_SURVEYED = "surveyed", S_SPLIT = "split", S_READY = "ready", S_FAILED = "failed";
    /** verdict values: ok, or why the game cannot be tried (the why key says it in words for the player) */
    public static final String V_OK = "ok", V_32BIT = "32bit", V_NO_CODE = "no-code", V_NO_SHADERS = "no-shaders", V_ERROR = "error";

    private static volatile File root;
    private static volatile long checkedAt, generation = -1;

    /** Called from NxApp.onCreate in every process of the app, with the app's files folder (Context.getFilesDir) */
    public static void attach(File filesDir) { if (root == null && filesDir != null) root = new File(filesDir, DIR); }

    /** files/peanuts/experimental, or null before attach (the JVM tests set it with setRoot) */
    public static File root() { return root; }

    /** For the JVM tests */
    public static void setRoot(File r) { root = r; generation = -1; checkedAt = 0; }

    /** A title's folder (it may not exist yet) */
    public static File dir(String titleId) { File r = root; return r == null ? null : new File(r, titleId.toUpperCase(java.util.Locale.ROOT)); }

    /** Whether the title has a provisional profile with a launcher row: Profile.of then knows it */
    public static boolean has(String titleId) {
        File d = titleId == null ? null : dir(titleId);
        return d != null && new File(d, ROW).isFile() && new File(d, GAME).isFile() && !S_FAILED.equals(lab(titleId).get(K_STATE));
    }

    /** Whether the title has a provisional profile that can be played (profile.bin written) */
    public static boolean ready(String titleId) {
        File d = titleId == null ? null : dir(titleId);
        return d != null && S_READY.equals(lab(titleId).get(K_STATE)) && new File(d, PROFILE_BIN).isFile();
    }

    /**
     * Whether the game has a provisional profile.bin to build and play with: written by the survey from its first guesses (the rewrite step reads it), then
     * again by the finish with the split's tables. A failed try has none to use
     */
    public static boolean usable(String titleId) {
        File d = titleId == null ? null : dir(titleId);
        return d != null && has(titleId) && new File(d, PROFILE_BIN).isFile();
    }

    /** Every row.tsv, one line each, for Profile.all; "" when there are none */
    public static String rows() {
        File r = root;
        File[] ds = r == null ? null : r.listFiles(File::isDirectory);
        if (ds == null) return "";
        Arrays.sort(ds);
        StringBuilder b = new StringBuilder();
        for (File d : ds) {
            if (!new File(d, GAME).isFile() || !has(d.getName())) continue;   // a failed try has no row: the game is "not supported" again and can be tried again
            String row = read(new File(d, ROW)).trim();
            if (row.isEmpty() || row.indexOf('\n') >= 0 || !row.startsWith(d.getName() + "\t")) continue;   // one row, for this folder's title only
            if (b.length() > 0) b.append('\n');
            b.append(row);
        }
        return b.toString();
    }

    /** The title IDs with a folder (also failed tries, which have no row) */
    public static List<String> titles() {
        File r = root;
        File[] ds = r == null ? null : r.listFiles(f -> f.isDirectory() && f.getName().matches("[0-9A-F]{16}"));
        List<String> out = new ArrayList<>();
        if (ds != null) { Arrays.sort(ds); for (File d : ds) out.add(d.getName()); }
        return out;
    }

    /** lab.tsv as a map (empty when absent) */
    public static Map<String, String> lab(String titleId) {
        Map<String, String> m = new LinkedHashMap<>();
        File d = dir(titleId);
        if (d == null) return m;
        for (String l : read(new File(d, LAB)).split("\n")) {
            int t = l.indexOf('\t');
            if (t > 0) m.put(l.substring(0, t).trim(), l.substring(t + 1).trim());
        }
        return m;
    }

    /** Writes lab.tsv (replacing it) and marks a change */
    public static void writeLab(String titleId, Map<String, String> m) throws IOException {
        File d = dir(titleId);
        if (d == null) throw new IOException("the app's storage is not ready");
        if (!d.isDirectory() && !d.mkdirs()) throw new IOException("cannot make " + d);
        StringBuilder b = new StringBuilder();
        for (Map.Entry<String, String> e : m.entrySet())
            b.append(e.getKey()).append('\t').append(e.getValue() == null ? "" : e.getValue().replace('\n', ' ').replace('\t', ' ')).append('\n');
        Files.write(new File(d, LAB).toPath(), b.toString().getBytes(StandardCharsets.UTF_8));
        touch();
    }

    /** Removes a title's provisional profile (the game's own files and its built pack are not touched here) */
    public static void forget(String titleId) {
        File d = dir(titleId);
        if (d != null) deleteTree(d);
        touch();
    }

    /** Marks a change: every process re-reads the rows (generation()) */
    public static void touch() {
        File r = root;
        if (r == null) return;
        try {
            if (!r.isDirectory()) r.mkdirs();
            File g = new File(r, GENERATION);
            Files.write(g.toPath(), Long.toString(System.currentTimeMillis()).getBytes(StandardCharsets.UTF_8));
        } catch (IOException ignored) {}
        checkedAt = 0;
    }

    /** A number that changes whenever a provisional profile changes, read from the disk at most every 500 ms (Profile.all compares it) */
    public static long generation() {
        long now = System.currentTimeMillis();
        if (generation >= 0 && now - checkedAt < 500) return generation;
        File r = root;
        File g = r == null ? null : new File(r, GENERATION);
        generation = g == null || !g.isFile() ? 0 : g.lastModified() ^ g.length() ^ read(g).hashCode();
        checkedAt = now;
        return generation;
    }

    static String read(File f) {
        try { return f.isFile() ? new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8) : ""; }
        catch (IOException e) { return ""; }
    }

    static void deleteTree(File f) {
        File[] k = f.listFiles();
        if (k != null) for (File c : k) deleteTree(c);
        f.delete();
    }
}
