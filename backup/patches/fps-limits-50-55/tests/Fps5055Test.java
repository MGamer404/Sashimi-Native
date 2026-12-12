package dev.nxnative.android;

/**
 * Checks the patched FrameRateCaps with the real class (compiled with Profile.java and a BuildConfig stub, as upstream's own tests do).
 * It checks only what the 50/55 patch promises, so upstream may add or remove OTHER rates without this failing.
 * Run by tools/run_jvm_tests.py on the build machine only: it executes upstream's code.
 */
public final class Fps5055Test {
    private static void check(boolean ok, String what) { if (!ok) throw new AssertionError(what); }
    private static int idx(int[] a, int v) { for (int i = 0; i < a.length; i++) if (a[i] == v) return i; return -1; }

    public static void main(String[] args) {
        int[] menu = FrameRateCaps.menu();
        check(FrameRateCaps.contains(menu, 55) && FrameRateCaps.contains(menu, 50), "the menu offers 55 and 50");
        check(idx(menu, 55) < idx(menu, 50) && idx(menu, 50) < idx(menu, 45), "55, 50, 45 come in that order");
        for (int hz : new int[] {60, 90, 120}) {
            int[] r = FrameRateCaps.rates(hz);
            check(FrameRateCaps.contains(r, 55) && FrameRateCaps.contains(r, 50), "rates(" + hz + ") offers 55 and 50");
            int[] shown = FrameRateCaps.onScreen(r, hz);
            check(FrameRateCaps.contains(shown, 55) && FrameRateCaps.contains(shown, 50), "55 and 50 are shown on a " + hz + " Hz screen");
            // a saved 55 or 50 is read back as itself (it used to come back as 45), and runs at that rate
            for (int[] c : new int[][] {{55, 55}, {57, 55}, {50, 50}, {52, 50}})
                check(FrameRateCaps.normalize(c[0], hz) == c[1], "normalize(" + c[0] + ", " + hz + ") is " + c[1] + ", not " + FrameRateCaps.normalize(c[0], hz));
            check(FrameRateCaps.normalize(49, hz) < 50 && FrameRateCaps.normalize(45, hz) == 45, "values below 50 still round as before");
            check(FrameRateCaps.limitRate(55, hz) == 55 && FrameRateCaps.limitRate(50, hz) == 50, "limitRate keeps 55 and 50 at " + hz + " Hz");
            check(FrameRateCaps.limitRate(0, hz) == 60, "the stored 0 is still 60 fps at " + hz + " Hz");
        }
        System.out.println("ok");
    }
}
