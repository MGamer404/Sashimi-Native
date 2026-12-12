package dev.nxnative.android;

import java.util.Arrays;
import java.util.List;

/** SASHIMI: the compiled app offers 50 and 55 fps and keeps every other frame limit as it was */
final class SashimiFpsCheck {
    private SashimiFpsCheck() {}

    private static int at(int[] a, int v) { for (int i = 0; i < a.length; i++) if (a[i] == v) return i; return -1; }

    static void run(String variant, String repo) {
        int[] menu = FrameRateCaps.menu();
        SashimiCheck.check(FrameRateCaps.contains(menu, 55) && FrameRateCaps.contains(menu, 50), "the menu offers 55 and 50");
        SashimiCheck.check(at(menu, 55) < at(menu, 50) && at(menu, 50) < at(menu, 45), "55, 50, 45 come in that order: " + Arrays.toString(menu));
        for (int hz : new int[] {60, 90, 120}) {
            int[] rates = FrameRateCaps.rates(hz);
            int[] shown = FrameRateCaps.onScreen(rates, hz);
            SashimiCheck.check(FrameRateCaps.contains(shown, 55) && FrameRateCaps.contains(shown, 50), "55 and 50 are shown on a " + hz + " Hz screen");
            int[] from30 = FrameRateCaps.rates(hz, 30);
            SashimiCheck.check(FrameRateCaps.contains(from30, 55) && !FrameRateCaps.contains(from30, 20), "a game that starts at 30 fps also gets 55 (" + hz + " Hz)");
            SashimiCheck.check(FrameRateCaps.normalize(55, hz) == 55 && FrameRateCaps.normalize(57, hz) == 55 && FrameRateCaps.normalize(50, hz) == 50
                    && FrameRateCaps.normalize(52, hz) == 50, "55 and 50 are read back as themselves (" + hz + " Hz)");
            SashimiCheck.check(FrameRateCaps.normalize(49, hz) == 45 && FrameRateCaps.normalize(45, hz) == 45 && FrameRateCaps.normalize(0, hz) == 0, "other values round as before (" + hz + " Hz)");
            SashimiCheck.check(FrameRateCaps.limitRate(55, hz) == 55 && FrameRateCaps.limitRate(50, hz) == 50 && FrameRateCaps.limitRate(0, hz) == 60, "the limit handed to the game is right (" + hz + " Hz)");
        }
        SashimiCheck.check(Integer.valueOf(55).equals(FrameRateCaps.migrate(55, false, true)) && Integer.valueOf(50).equals(FrameRateCaps.migrate(50, false, true)), "55 and 50 survive a game moving to the frame limit list");
        SashimiCheck.check(Prefs.paceOf(55) == 55 && Prefs.paceOf(50) == 50 && Prefs.paceOf(45) == 45 && Prefs.paceOf(60) == 0, "saved frame limits are read back right");
        int n = Prefs.PACE_CAPS.length;
        SashimiCheck.check(Prefs.PACE_CAPS[0] == 0 && Prefs.PACE_CAPS[n - 2] == 55 && Prefs.PACE_CAPS[n - 1] == 50, "the stored list ends in 55, 50: " + Arrays.toString(Prefs.PACE_CAPS));
        List<String> pace = Arrays.asList(Recommend.PACE);
        SashimiCheck.check(pace.contains("55") && pace.contains("50"), "the maintainer's recommendations accept 55 and 50: " + pace);
    }
}
