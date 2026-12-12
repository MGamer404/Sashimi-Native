package dev.nxnative.android;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * SASHIMI: what the COMPILED app does, after our code was plugged in. It asks the app's own classes, so upstream may
 * rewrite their insides freely; only a change in what they do fails here. Run by tools/check_build.py on the build
 * machine only (it runs upstream's code). Arguments: features, version, variant, repository.
 */
public final class SashimiCheck {
    private static final List<String> failures = new ArrayList<>();

    private static void check(boolean ok, String what) {
        System.out.println((ok ? "ok    " : "FAIL  ") + what);
        if (!ok) failures.add(what);
    }

    private static boolean present(String name) {
        try { Class.forName("dev.nxnative.android." + name, false, SashimiCheck.class.getClassLoader()); return true; }
        catch (ClassNotFoundException e) { return false; }
    }

    private static Object constant(String name) throws Exception {
        java.lang.reflect.Field f = BuildConfig.class.getDeclaredField(name);
        f.setAccessible(true);
        return f.get(null);
    }

    public static void main(String[] args) throws Exception {
        Set<String> features = new HashSet<>(Arrays.asList(args[0].split(",")));
        String version = args[1], variant = args[2], repo = args[3];

        check(Boolean.TRUE.equals(constant("NX_RELEASE")), "it is built as a release (remote control off, no test file)");
        check(("peanuts-native-" + version).equals(constant("NX_PEANUTS_ID")), "it calls itself peanuts-native-" + version + " (says " + constant("NX_PEANUTS_ID") + ")");
        check("dev.nxnative.android.sashimi".equals(constant("APPLICATION_ID")), "its app id is Sashimi's");
        check(!(boolean) AdbControl.class.getDeclaredMethod("allowed", boolean.class, boolean.class).invoke(null, true, false), "a release takes no remote commands unless the user allows it");

        if (features.contains("updater")) Updates.check(variant, repo);
        if (features.contains("fps")) Fps.check();
        else check(!FrameRateCaps.contains(FrameRateCaps.menu(), 55) && !FrameRateCaps.contains(FrameRateCaps.menu(), 50), "no 50/55 fps in this variant");
        check(present("SashimiShortcutPicker") == features.contains("picker"), "the create-shortcut screen is " + (features.contains("picker") ? "in" : "not in") + " the app");

        if (!failures.isEmpty()) {
            System.out.println(failures.size() + " check(s) failed");
            System.exit(1);
        }
        System.out.println("all checks passed");
    }

    private static final class Updates {
        static void check(String variant, String repo) {
            List<UpdateCheck.Source> sources = SashimiUpdates.sources(null);
            SashimiCheck.check(sources.size() == 1 && sources.get(0).api.contains("/repos/" + repo + "/releases"), "updates come from " + repo + " only");
            UpdateCheck.Source source = sources.get(0);
            List<String> variants = new ArrayList<>(Arrays.asList("standard", "fps-only", "shortcut-picker-only"));
            variants.remove(variant);
            variants.add(variant);   // ours last: without the hook the app would take another variant's file
            List<UpdateCheck.Asset> assets = new ArrayList<>();
            for (String v : variants) assets.add(asset(repo, v));
            UpdateCheck.Asset got = UpdateCheck.apk(new UpdateCheck.Release("v9.9.9-1", false, false, "", assets, source));
            SashimiCheck.check(got != null && got.name.equals("SashimiNative-9.9.9-" + variant + ".apk"), "an update takes the " + variant + " file (takes " + (got == null ? "none" : got.name) + ")");
            assets.remove(assets.size() - 1);
            SashimiCheck.check(UpdateCheck.apk(new UpdateCheck.Release("v9.9.9-1", false, false, "", assets, source)) == null, "a release without the " + variant + " file is not offered");
        }

        private static UpdateCheck.Asset asset(String repo, String v) {
            String name = "SashimiNative-9.9.9-" + v + ".apk";
            char[] digest = new char[64];
            Arrays.fill(digest, 'a');
            return new UpdateCheck.Asset(name, "https://github.com/" + repo + "/releases/download/v9.9.9-1/" + name, 1L, "sha256:" + new String(digest));
        }
    }

    private static final class Fps {
        private static int at(int[] a, int v) { for (int i = 0; i < a.length; i++) if (a[i] == v) return i; return -1; }

        static void check() {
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
}
