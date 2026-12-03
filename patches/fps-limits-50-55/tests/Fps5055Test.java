package dev.nxnative.android;

/**
 * Checks the patched FrameRateCaps with the real class (compiled with Profile.java and a BuildConfig stub, as upstream's own tests do).
 * Run by tools/run_jvm_tests.py on the build machine only: it executes upstream's code.
 */
public final class Fps5055Test {
    private static void check(boolean ok, String what) { if (!ok) throw new AssertionError(what); }
    private static int idx(int[] a, int v) { for (int i = 0; i < a.length; i++) if (a[i] == v) return i; return -1; }

    public static void main(String[] args) {
        int[] menu = FrameRateCaps.menu();
        check(FrameRateCaps.contains(menu, 55) && FrameRateCaps.contains(menu, 50), "the menu offers 55 and 50");
        check(idx(menu, 55) >= 0 && idx(menu, 55) < idx(menu, 50) && idx(menu, 50) < idx(menu, 45), "55, 50, 45 come in that order");
        for (int v : new int[] {FrameRateCaps.GAME_OWNED, 120, 90, 0, 45, 40, 30, 20})
            check(FrameRateCaps.contains(menu, v), "the old choice " + v + " is still in the menu");

        for (int max : new int[] {60, 90, 120}) {
            int[] r = FrameRateCaps.rates(max);
            check(FrameRateCaps.contains(r, 55) && FrameRateCaps.contains(r, 50), "rates(" + max + ") offers 55 and 50");
            for (int v : new int[] {FrameRateCaps.GAME_OWNED, 0, 45, 40, 30, 20})
                check(FrameRateCaps.contains(r, v), "rates(" + max + ") still has " + v);
            check(FrameRateCaps.contains(r, 90) == (max >= 90) && FrameRateCaps.contains(r, 120) == (max >= 120), "rates(" + max + ") keeps its upper limits as before");
        }
        int[] floor30 = FrameRateCaps.rates(120, 30);
        check(FrameRateCaps.contains(floor30, 55) && FrameRateCaps.contains(floor30, 50) && FrameRateCaps.contains(floor30, 30) && !FrameRateCaps.contains(floor30, 20),
              "a profile with a 30 fps floor keeps 55 and 50 and drops 20");

        // saved values are read back as themselves (a saved 55 used to come back as 45)
        int[][] cases = {{55, 55}, {50, 50}, {57, 55}, {52, 50}, {49, 45}, {45, 45}, {44, 40}, {40, 40}, {30, 30}, {20, 20}, {15, 20}, {60, 0}, {0, 0}, {-1, 0}};
        for (int hz : new int[] {60, 120})
            for (int[] c : cases) check(FrameRateCaps.normalize(c[0], hz) == c[1], "normalize(" + c[0] + ", " + hz + ") is " + c[1] + ", not " + FrameRateCaps.normalize(c[0], hz));
        check(FrameRateCaps.normalize(FrameRateCaps.GAME_OWNED, 60) == FrameRateCaps.GAME_OWNED, "Game owned stays Game owned");

        // a limit of 55 or 50 runs at 55 or 50 on every screen, and is never hidden by a slow screen
        for (int hz : new int[] {60, 90, 120}) {
            check(FrameRateCaps.limitRate(55, hz) == 55 && FrameRateCaps.limitRate(50, hz) == 50, "limitRate keeps 55 and 50 at " + hz + " Hz");
            check(FrameRateCaps.limitRate(0, hz) == 60, "the stored 0 is still 60 fps at " + hz + " Hz");
        }
        for (int hz : new int[] {48, 60, 90, 120}) {
            int[] shown = FrameRateCaps.onScreen(FrameRateCaps.rates(120), hz);
            check(FrameRateCaps.contains(shown, 55) && FrameRateCaps.contains(shown, 50), "55 and 50 are shown on a " + hz + " Hz screen");
        }
        System.out.println("ok");
    }
}
