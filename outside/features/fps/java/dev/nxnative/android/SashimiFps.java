package dev.nxnative.android;

/**
 * SASHIMI: 50 and 55 fps frame limits. Each method takes what upstream's method (or list) gives and adds the two rates;
 * outside/Plug.java plugs them in. They only ever add: if upstream offers 50 or 55 itself, nothing is doubled.
 */
final class SashimiFps {
    private SashimiFps() {}

    private static final int[] ADDED = {55, 50};

    /** FrameRateCaps.menu() and rates(int): the frame limit lists (they have "Game owned" and 45) get 55 and 50 before 45 */
    static int[] list(int[] rates) {
        if (!FrameRateCaps.contains(rates, FrameRateCaps.GAME_OWNED) || !FrameRateCaps.contains(rates, 45)) return rates;
        int[] out = rates;
        for (int k = ADDED.length - 1; k >= 0; k--) {
            int v = ADDED[k];
            if (FrameRateCaps.contains(out, v)) continue;
            int at = 0;
            while (out[at] != 45 && !(out[at] > 0 && out[at] < v)) at++;
            int[] wider = new int[out.length + 1];
            System.arraycopy(out, 0, wider, 0, at);
            wider[at] = v;
            System.arraycopy(out, at, wider, at + 1, out.length - at);
            out = wider;
        }
        return out;
    }

    static int[] list(int[] rates, int maximum) { return list(rates); }

    /** Prefs.paceOf(int): upstream rounds a saved 55 or 50 down to 45; give it back */
    static int round(int result, int value) {
        return result == 45 && value >= 50 && value < 60 ? (value >= 55 ? 55 : 50) : result;
    }

    /** FrameRateCaps.normalize(int, int) */
    static int round(int result, int value, int maximum) { return round(result, value); }

    /** FrameRateCaps.migrate: a game that moves to the frame limit list keeps a saved 55 or 50 */
    static Integer migrated(Integer result, int stored, boolean wasLimited, boolean nowLimited) {
        return result != null && nowLimited && !wasLimited ? (Integer) round(result, stored) : result;
    }

    /** Prefs.PACE_CAPS: added at the END, so every saved choice keeps its meaning */
    static int[] stored(int[] caps) {
        int[] out = caps;
        for (int v : ADDED) {
            if (FrameRateCaps.contains(out, v)) continue;
            out = java.util.Arrays.copyOf(out, out.length + 1);
            out[out.length - 1] = v;
        }
        return out;
    }

    /** Recommend.PACE: the same list as text */
    static String[] stored(String[] caps) {
        String[] out = caps;
        for (int v : ADDED) {
            if (java.util.Arrays.asList(out).contains(String.valueOf(v))) continue;
            out = java.util.Arrays.copyOf(out, out.length + 1);
            out[out.length - 1] = String.valueOf(v);
        }
        return out;
    }
}
