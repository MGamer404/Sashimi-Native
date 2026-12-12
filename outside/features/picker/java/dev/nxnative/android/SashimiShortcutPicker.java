package dev.nxnative.android;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.ShortcutInfo;
import android.content.pm.ShortcutManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.drawable.Icon;
import android.os.Bundle;
import android.util.Log;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseAdapter;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;

import java.io.File;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * SASHIMI: the "create shortcut" screen other apps (game frontends, launchers) open to list this app's games.
 * <p>
 * Android lets another app see an app's shortcuts only through the manifest or through an activity that answers
 * {@code android.intent.action.CREATE_SHORTCUT}; the app's pinned and recent-game shortcuts are visible to the home-screen
 * launcher alone. This is that activity: it lists the library (the same list Home shows), the user picks one game, and the result
 * carries a normal shortcut (name, cover as icon, launch intent) both the modern way (ShortcutManager.createShortcutResultIntent)
 * and the old way (EXTRA_SHORTCUT_INTENT / NAME / ICON), because frontends read either.
 * <p>
 * The launch intent names {@code dev.peanuts.launch.LaunchActivity}, an EXPORTED alias of FrontendLaunch (which itself is not exported,
 * so the other app, starting the intent from its own process, could not reach it). The alias takes the extra {@code title_id} and
 * looks it up in the library again, so the intent never carries a path.
 */
public final class SashimiShortcutPicker extends Activity {
    private static final String LAUNCH_ALIAS = "dev.peanuts.launch.LaunchActivity";

    private List<Game> games = Collections.emptyList();
    private final Map<String, Bitmap> thumbs = new HashMap<>();
    private final Set<String> asked = new HashSet<>();
    private final ExecutorService pool = Executors.newFixedThreadPool(2);
    private BaseAdapter adapter;

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        setResult(RESULT_CANCELED);
        int pad = dp(16);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        TextView head = new TextView(this);
        head.setText("Pick a game to add");
        head.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        head.setPadding(pad, pad, pad, pad / 2);
        root.addView(head);
        ListView list = new ListView(this);
        root.addView(list, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        setContentView(root);

        adapter = new BaseAdapter() {
            @Override public int getCount() { return games.size(); }
            @Override public Object getItem(int i) { return games.get(i); }
            @Override public long getItemId(int i) { return i; }
            @Override public View getView(int i, View convert, ViewGroup parent) {
                LinearLayout row;
                ImageView img;
                TextView name;
                if (convert instanceof LinearLayout) {
                    row = (LinearLayout) convert;
                    img = (ImageView) row.getChildAt(0);
                    name = (TextView) row.getChildAt(1);
                } else {
                    row = new LinearLayout(SashimiShortcutPicker.this);
                    row.setOrientation(LinearLayout.HORIZONTAL);
                    row.setGravity(Gravity.CENTER_VERTICAL);
                    row.setPadding(pad, dp(8), pad, dp(8));
                    img = new ImageView(SashimiShortcutPicker.this);
                    img.setScaleType(ImageView.ScaleType.CENTER_CROP);
                    row.addView(img, new LinearLayout.LayoutParams(dp(48), dp(48)));
                    name = new TextView(SashimiShortcutPicker.this);
                    name.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
                    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
                    lp.leftMargin = pad;
                    row.addView(name, lp);
                }
                Game g = games.get(i);
                name.setText(g.name == null || g.name.isEmpty() ? g.titleId : g.name);
                Bitmap b = thumbs.get(g.titleId);
                if (b != null) img.setImageBitmap(b);
                else { img.setImageDrawable(null); thumb(g); }
                return row;
            }
        };
        list.setAdapter(adapter);
        list.setOnItemClickListener((p, v, pos, id) -> pick(games.get(pos)));

        new Thread(() -> {
            List<Game> l = Game.load(this);
            Collections.sort(l, (a, b) -> String.valueOf(a.name).compareToIgnoreCase(String.valueOf(b.name)));
            runOnUiThread(() -> {
                if (isFinishing()) return;
                games = l;
                if (l.isEmpty()) head.setText("No games in the library yet. Add a game in " + getString(R.string.app_name) + " first.");
                adapter.notifyDataSetChanged();
            });
        }, "sashimi-picker").start();
    }

    @Override protected void onDestroy() {
        pool.shutdownNow();
        super.onDestroy();
    }

    private int dp(int v) { return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()); }

    /** The library's cached cover (files/icons/<title ID>.png), or null */
    private File coverFile(Game g) {
        File dir = new File(getFilesDir(), "icons");
        File f = new File(dir, g.titleId.toUpperCase(Locale.ROOT) + ".png");
        return f.isFile() ? f : new File(dir, g.titleId + ".png");
    }

    private static Bitmap decode(File f, int max) {
        if (f == null || !f.isFile()) return null;
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(f.getPath(), o);
        int s = 1;
        while (o.outWidth / (s * 2) >= max && o.outHeight / (s * 2) >= max) s *= 2;
        o = new BitmapFactory.Options();
        o.inSampleSize = s;
        return BitmapFactory.decodeFile(f.getPath(), o);
    }

    /** Loads a row's cover off the main thread, once per game */
    private void thumb(Game g) {
        if (!asked.add(g.titleId)) return;
        try {
            pool.execute(() -> {
                Bitmap b = decode(coverFile(g), 160);
                if (b == null) return;
                runOnUiThread(() -> { if (!isFinishing()) { thumbs.put(g.titleId, b); adapter.notifyDataSetChanged(); } });
            });
        } catch (RuntimeException e) { /* the screen is closing */ }
    }

    /** The icon the other app gets: the cover fitted in a square, or a letter tile (banana yellow) for a game with no cover yet */
    private Bitmap squareIcon(Game g, String label) {
        int size = 256;
        Bitmap out = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        Canvas cv = new Canvas(out);
        Bitmap cover = decode(coverFile(g), size);
        if (cover != null && cover.getWidth() > 0 && cover.getHeight() > 0) {
            cv.drawColor(Color.rgb(32, 32, 32));
            float k = Math.min((float) size / cover.getWidth(), (float) size / cover.getHeight());
            int w = Math.round(cover.getWidth() * k), h = Math.round(cover.getHeight() * k);
            int x = (size - w) / 2, y = (size - h) / 2;
            cv.drawBitmap(cover, null, new Rect(x, y, x + w, y + h), new Paint(Paint.FILTER_BITMAP_FLAG | Paint.ANTI_ALIAS_FLAG));
            return out;
        }
        cv.drawColor(Color.rgb(255, 216, 59));
        String n = label == null ? "" : label.trim();
        String letter = n.isEmpty() ? "?" : n.substring(0, n.offsetByCodePoints(0, 1)).toUpperCase(Locale.ROOT);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setColor(Color.rgb(58, 42, 0));
        p.setTextSize(size * 0.4f);
        p.setTextAlign(Paint.Align.CENTER);
        Rect r = new Rect();
        p.getTextBounds(letter, 0, letter.length(), r);
        cv.drawText(letter, size / 2f, size / 2f - r.exactCenterY(), p);
        return out;
    }

    private void pick(Game g) {
        String tid = g.titleId.toUpperCase(Locale.ROOT);
        String label = g.name == null || g.name.isEmpty() ? tid : g.name;
        // an explicit intent at the exported alias: the other app starts it from its own process
        Intent launch = new Intent(Intent.ACTION_MAIN).setClassName(getPackageName(), LAUNCH_ALIAS)
                .putExtra("title_id", tid).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        new Thread(() -> {
            Bitmap icon = squareIcon(g, label);
            runOnUiThread(() -> finishWith(tid, label, launch, icon));
        }, "sashimi-picker-icon").start();
    }

    private void finishWith(String tid, String label, Intent launch, Bitmap icon) {
        if (isFinishing()) return;
        Intent result = new Intent();
        try {
            ShortcutManager sm = getSystemService(ShortcutManager.class);
            if (sm != null) {
                ShortcutInfo info = new ShortcutInfo.Builder(this, "pick-" + tid)
                        .setShortLabel(label.length() > 25 ? label.substring(0, 24) + "…" : label)
                        .setLongLabel(label)
                        .setIcon(Icon.createWithBitmap(icon))
                        .setIntent(launch)
                        .build();
                Intent r = sm.createShortcutResultIntent(info);
                if (r != null) result = r;
            }
        } catch (RuntimeException e) {
            Log.w("sashimi", "createShortcutResultIntent failed: " + e);
        }
        // the old way, which most frontends read
        result.putExtra(Intent.EXTRA_SHORTCUT_INTENT, launch);
        result.putExtra(Intent.EXTRA_SHORTCUT_NAME, label);
        result.putExtra(Intent.EXTRA_SHORTCUT_ICON, icon);
        setResult(RESULT_OK, result);
        finish();
    }
}
