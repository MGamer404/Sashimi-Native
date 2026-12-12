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
 * <p>
 * This file holds what every variant needs. A feature's own checks are in outside/features/(feature)/test and are only
 * compiled for a variant that has the feature, so one feature's trouble never stops a variant without it.
 */
public final class SashimiCheck {
    private static final List<String> failures = new ArrayList<>();

    static void check(boolean ok, String what) {
        System.out.println((ok ? "ok    " : "FAIL  ") + what);
        if (!ok) failures.add(what);
    }

    private static boolean present(String name) {
        try { Class.forName("dev.nxnative.android." + name, false, SashimiCheck.class.getClassLoader()); return true; }
        catch (ClassNotFoundException e) { return false; }
    }

    private static Object constant(String name) {
        try {
            java.lang.reflect.Field f = BuildConfig.class.getDeclaredField(name);
            f.setAccessible(true);
            return f.get(null);
        } catch (ReflectiveOperationException e) { return null; }
    }

    private static boolean remoteControlStaysOff() {
        try {
            java.lang.reflect.Method m = Class.forName("dev.nxnative.android.AdbControl").getDeclaredMethod("allowed", boolean.class, boolean.class);
            m.setAccessible(true);
            return Boolean.FALSE.equals(m.invoke(null, true, false));
        } catch (ReflectiveOperationException e) { return false; }
    }

    private static void feature(String name, String variant, String repo) throws Exception {
        java.lang.reflect.Method m = Class.forName("dev.nxnative.android." + name).getDeclaredMethod("run", String.class, String.class);
        m.setAccessible(true);
        m.invoke(null, variant, repo);
    }

    public static void main(String[] args) throws Exception {
        Set<String> features = new HashSet<>(Arrays.asList(args[0].split(",")));
        String version = args[1], variant = args[2], repo = args[3];

        check(Boolean.TRUE.equals(constant("NX_RELEASE")), "it is built as a release (remote control off, no test file)");
        check(("peanuts-native-" + version).equals(constant("NX_PEANUTS_ID")), "it calls itself peanuts-native-" + version + " (says " + constant("NX_PEANUTS_ID") + ")");
        check("dev.nxnative.android.sashimi".equals(constant("APPLICATION_ID")), "its app id is Sashimi's");
        check(remoteControlStaysOff(), "a release takes no remote commands unless the user allows it");

        if (features.contains("updater")) feature("SashimiUpdatesCheck", variant, repo);
        if (features.contains("fps")) feature("SashimiFpsCheck", variant, repo);
        else check(!present("SashimiFps"), "no 50/55 fps code in this variant");
        check(present("SashimiShortcutPicker") == features.contains("picker"), "the create-shortcut screen is " + (features.contains("picker") ? "in" : "not in") + " the app");

        if (!failures.isEmpty()) {
            System.out.println(failures.size() + " check(s) failed");
            System.exit(1);
        }
        System.out.println("all checks passed");
    }
}
