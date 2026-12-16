package org.frontierhub.launcher;

import android.app.Activity;
import android.content.Intent;
import android.app.PendingIntent;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import java.io.File;
import java.io.InputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;

@SuppressWarnings("deprecation")
final class FixtureInstaller {
    static final String PKG = "org.frontierhub.fixture";
    static final String DEMO = "org.frontierhub.launcher.installpreview";
    static int activeSession = -1;
    static HubActivity foreground;

    static int next(Activity a) {
        if (Build.VERSION.SDK_INT < 31 || !DEMO.equals(a.getPackageName())) return 0;
        PackageManager pm = a.getPackageManager();
        try {
            PackageInfo p = pm.getPackageInfo(PKG, PackageManager.GET_SIGNING_CERTIFICATES);
            PackageInfo self = pm.getPackageInfo(a.getPackageName(), PackageManager.GET_SIGNING_CERTIFICATES);
            return sameSigner(p, self) && p.getLongVersionCode() == 1 ? 2 : 0;
        } catch (PackageManager.NameNotFoundException missing) { return 1; }
    }

    private static boolean sameSigner(PackageInfo first, PackageInfo second) {
        return first.signingInfo != null && second.signingInfo != null
            && first.signingInfo.getApkContentsSigners().length == 1
            && java.util.Arrays.equals(first.signingInfo.getApkContentsSigners(),
                                      second.signingInfo.getApkContentsSigners());
    }

    private static byte[] readBounded(InputStream in, int limit) throws IOException {
        java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
        byte[] block = new byte[4096];
        for (int n; (n = in.read(block)) != -1;) {
            if (n > limit - out.size()) throw new IOException("内置资源过大");
            out.write(block, 0, n);
        }
        return out.toByteArray();
    }

    static String request(Activity a, int version) throws Exception {
        if (version < 1 || version != next(a)) throw new IOException("测试应用状态已改变");
        PackageManager pm = a.getPackageManager();
        if (!pm.canRequestPackageInstalls()) {
            a.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + a.getPackageName())));
            return "若愿意授权此测试平台，请在系统页确认；返回后再点按钮。";
        }

        String name = "fixture-" + version + ".apk";
        byte[] bytes, hash;
        try (InputStream in = a.getAssets().open(name)) {
            bytes = readBounded(in, 1024 * 1024);
        }
        try (InputStream in = a.getAssets().open(name + ".sha256")) {
            hash = readBounded(in, 64);
        }
        if (bytes.length == 0 || bytes.length > 1024 * 1024 || hash.length != 64)
            throw new IOException("内置包大小无效");
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(bytes);
        StringBuilder hex = new StringBuilder(64);
        for (byte b : digest) hex.append(String.format(java.util.Locale.ROOT, "%02x", b & 255));
        if (!MessageDigest.isEqual(hash, hex.toString().getBytes(StandardCharsets.US_ASCII)))
            throw new IOException("内置包摘要不匹配");

        File candidate = File.createTempFile("fixture-", ".apk", a.getCacheDir());
        try {
            try (java.io.FileOutputStream out = new java.io.FileOutputStream(candidate)) {
                out.write(bytes);
            }
            PackageInfo archive = pm.getPackageArchiveInfo(candidate.getPath(),
                    PackageManager.GET_SIGNING_CERTIFICATES);
            PackageInfo self = pm.getPackageInfo(a.getPackageName(), PackageManager.GET_SIGNING_CERTIFICATES);
            if (archive == null || !PKG.equals(archive.packageName)
                    || archive.getLongVersionCode() != version || !sameSigner(archive, self)
                    || version != next(a)) throw new IOException("内置包的身份、签名或版本无效");

            if (activeSession != -1) throw new IOException("已有安装会话");
            PackageInstaller installer = pm.getPackageInstaller();
            var params = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
            params.setAppPackageName(PKG);
            params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED);
            params.setSize(bytes.length);
            int id = installer.createSession(params);
            activeSession = id;
            try (var session = installer.openSession(id)) {
                try (var out = session.openWrite("base.apk", 0, bytes.length)) {
                    out.write(bytes);
                    session.fsync(out);
                }
                if (version != next(a)) throw new IOException("测试应用状态已改变");
                Intent callback = new Intent(a, FixtureInstallReceiver.class)
                        .setAction(DEMO + ".SESSION_RESULT")
                        .setData(Uri.parse("frontier-preview://session/" + id));
                PendingIntent status = PendingIntent.getBroadcast(a, id, callback, PendingIntent.FLAG_MUTABLE);
                session.commit(status.getIntentSender());
            } catch (Exception failure) {
                activeSession = -1;
                installer.abandonSession(id);
                throw failure;
            }
            return "等待 Android 系统确认。";
        } finally {
            candidate.delete();
        }
    }
}
