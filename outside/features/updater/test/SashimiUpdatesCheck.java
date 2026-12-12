package dev.nxnative.android;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** SASHIMI: the updater of the compiled app looks only at our releases and takes its own variant's file */
final class SashimiUpdatesCheck {
    private SashimiUpdatesCheck() {}

    static void run(String variant, String repo) {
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
