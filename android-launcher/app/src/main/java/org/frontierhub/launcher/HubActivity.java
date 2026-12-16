package org.frontierhub.launcher;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.os.Build;
import android.util.JsonReader;
import android.util.JsonToken;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.StringReader;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

public final class HubActivity extends Activity {
    private static final class Entry {
        final String id, channel;
        Entry(String id, String channel) { this.id = id; this.channel = channel; }
    }
    private static final int MAX_CATALOG_BYTES = 256 * 1024;
    // This baked-in test binding is not supplied by a catalog. There is
    // deliberately no default binding to UF's existing debug APK.
    private static final String FIXTURE_PACKAGE =
        "org.frontierhub.fixture";

    @Override protected void onResume() {
        super.onResume();
        if (FixtureInstaller.DEMO.equals(getPackageName())) FixtureInstaller.foreground = this;
        render();
    }

    @Override protected void onPause() {
        if (FixtureInstaller.foreground == this) FixtureInstaller.foreground = null;
        super.onPause();
    }

    void installResult() { render(); }

    private int dp(int n) { return Math.round(n * getResources().getDisplayMetrics().density); }

    private void text(LinearLayout list, String message, int sp) {
        TextView item = new TextView(this);
        item.setText(message);
        item.setTextSize(sp);
        item.setPadding(0, dp(4), 0, dp(4));
        list.addView(item);
    }

    @SuppressWarnings("deprecation")
    private void render() {
        ScrollView scroll = new ScrollView(this);
        LinearLayout list = new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);
        list.setPadding(dp(18), dp(16), dp(18), dp(16));
        scroll.addView(list);
        scroll.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                Insets edge = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                view.setPadding(edge.left, edge.top, edge.right, edge.bottom);
            } else {
                view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            }
            return insets;
        });
        setContentView(scroll);
        scroll.requestApplyInsets();
        text(list, "Frontier Hub", 26);
        text(list, FixtureInstaller.DEMO.equals(getPackageName()) ? "离线安装实验 · 仅限内置测试应用" : "离线目录预览 · 未接入可信安装源", 15);
        try {
            List<Entry> entries = readCatalog();
            if (entries.isEmpty()) text(list, "空应用库 · 平台可独立运行", 18);
            for (Entry entry : entries) renderEntry(list, entry);
        } catch (IOException | IllegalStateException malformed) {
            text(list, "目录无法读取，已停用启动入口", 17);
        }
    }

    private void renderEntry(LinearLayout list, Entry entry) {
        String title = switch (entry.id) {
            case "unbroken-frontier" -> "Unbroken Frontier";
            case "platform-check" -> "Platform Check（仅测试）";
            default -> entry.id;
        };
        text(list, title, 20);
        text(list, "渠道：" + (entry.channel.equals("stable") ? "稳定" : "测试"), 14);
        String trustedFixturePackage = entry.channel.equals("preview") && entry.id.equals("platform-check")
            ? FIXTURE_PACKAGE : null;
        if (trustedFixturePackage == null) {
            text(list, "Android 发行身份尚未绑定", 15);
        } else if (launchIntent(trustedFixturePackage) == null) {
            text(list, "未安装或没有可用启动入口", 15);
        } else {
            text(list, "测试应用已安装", 15);
            Button open = new Button(this);
            open.setText("打开测试应用");
            open.setOnClickListener(v -> openApp(trustedFixturePackage));
            list.addView(open);
        }
        int next = trustedFixturePackage == null ? 0 : FixtureInstaller.next(this);
        if (next > 0) {
            Button install = new Button(this);
            install.setText(next == 1 ? "安装内置测试应用 A" : "将测试应用升级到 B");
            install.setOnClickListener(v -> {
                try {
                    Toast.makeText(this, FixtureInstaller.request(this, next), Toast.LENGTH_LONG).show();
                } catch (Exception invalid) {
                    Toast.makeText(this, "无法交给系统安装器：" + invalid.getMessage(), Toast.LENGTH_LONG).show();
                }
            });
            list.addView(install);
        }

    }

    private List<Entry> readCatalog() throws IOException {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        try (InputStream in = getAssets().open("catalog.json")) {
            byte[] block = new byte[4096];
            for (int size; (size = in.read(block)) != -1;) {
                if (size > MAX_CATALOG_BYTES - bytes.size()) throw new IOException("catalog limit");
                bytes.write(block, 0, size);
            }
        }
        String raw = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(bytes.toByteArray())).toString();
        List<Entry> rows = new ArrayList<>();
        Set<String> fields = new HashSet<>(), entries = new HashSet<>();
        try (JsonReader reader = new JsonReader(new StringReader(raw))) {
            reader.setLenient(false);
            reader.beginObject();
            while (reader.hasNext()) {
                String key = reader.nextName();
                if (!fields.add(key)) throw new IOException("duplicate field");
                if (key.equals("schema")) {
                    if (reader.peek() != JsonToken.NUMBER || !reader.nextString().equals("1")) {
                        throw new IOException("schema");
                    }
                } else if (key.equals("apps")) {
                    reader.beginArray();
                    while (reader.hasNext()) {
                        if (rows.size() >= 256) throw new IOException("catalog size");
                        Entry row = readRow(reader);
                        if (!entries.add(row.id + "/" + row.channel)) throw new IOException("duplicate app/channel");
                        rows.add(row);
                    }
                    reader.endArray();
                } else throw new IOException("catalog field");
            }
            reader.endObject();
            if (fields.size() != 2 || reader.peek() != JsonToken.END_DOCUMENT) throw new IOException("catalog fields");
        }
        return rows;
    }

    private Entry readRow(JsonReader reader) throws IOException {
        String id = null, channel = null, manifest = null;
        Set<String> fields = new HashSet<>();
        reader.beginObject();
        while (reader.hasNext()) {
            String key = reader.nextName();
            if (!fields.add(key) || reader.peek() != JsonToken.STRING) throw new IOException("app field");
            String value = reader.nextString();
            switch (key) {
                case "app_id": id = value; break;
                case "channel": channel = value; break;
                case "manifest": manifest = value; break;
                default: throw new IOException("app field");
            }
        }
        reader.endObject();
        if (id == null || id.length() > 64 || !id.matches("[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*")
                || !("stable".equals(channel) || "preview".equals(channel))
                || !("releases/" + id + "/" + channel + ".json").equals(manifest)) {
            throw new IOException("catalog entry");
        }
        return new Entry(id, channel);
    }

    private Intent launchIntent(String expectedPackage) {
        try {
            PackageManager packages = getPackageManager();
            // Both test APKs in one batch share a signer. An unrelated APK
            // with the same package name must never gain a launch button.
            if (packages.checkSignatures(getPackageName(), expectedPackage)
                    != PackageManager.SIGNATURE_MATCH) return null;
            Intent intent = packages.getLaunchIntentForPackage(expectedPackage);
            ComponentName component = intent == null ? null : intent.getComponent();
            return component != null && expectedPackage.equals(component.getPackageName()) ? intent : null;
        } catch (SecurityException denied) { return null; }
    }

    private void openApp(String expectedPackage) {
        Intent target = launchIntent(expectedPackage);
        if (target != null) {
            try { startActivity(target); return; }
            catch (ActivityNotFoundException | SecurityException unavailable) { /* Changed since display. */ }
        }
        Toast.makeText(this, "无法打开此应用", Toast.LENGTH_SHORT).show();
        render();
    }
}
