package dev.nxnative.android;

import android.content.Context;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * SASHIMI: where the app looks for updates and which file of a release it takes. The rest of updating (the popup, the
 * download, the checks on the file, the install) stays upstream's own. outside/Plug.java plugs these two in:
 * Updater.sources(Context) returns {@link #sources}, and UpdateCheck.apk(Release) gets its release through {@link #ownFiles}.
 */
final class SashimiUpdates {
    private SashimiUpdates() {}

    private static final String OWN = "-" + BuildConfig.SASHIMI_VARIANT + ".apk";

    /** Only this repository's releases */
    static List<UpdateCheck.Source> sources(Context c) {
        List<UpdateCheck.Source> l = new ArrayList<>();
        l.add(UpdateCheck.github(BuildConfig.SASHIMI_REPO));
        return l;
    }

    /** The release with only this variant's file among its assets, so an update keeps the same features */
    static UpdateCheck.Release ownFiles(UpdateCheck.Release r) {
        if (r == null || r.assets == null) return r;
        List<UpdateCheck.Asset> own = new ArrayList<>();
        for (UpdateCheck.Asset a : r.assets)
            if (a != null && a.name != null && a.name.toLowerCase(Locale.ROOT).endsWith(OWN)) own.add(a);
        return new UpdateCheck.Release(r.tag, r.draft, r.prerelease, r.body, own, r.source);
    }
}
