package org.frontierhub.launcher;

import android.app.Activity;
import android.content.Intent;
import android.content.ComponentName;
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
    static final String MIME = "application/vnd.android.package-archive";
    static String authority(Activity a) { return a.getPackageName() + ".fixtureapk"; }

    static int next(Activity a) {
        if (Build.VERSION.SDK_INT < 28 || !DEMO.equals(a.getPackageName())) return 0;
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

            Uri uri = Uri.parse("content://" + authority(a) + "/" + name);
            Intent install = new Intent(Intent.ACTION_INSTALL_PACKAGE);
            install.setDataAndType(uri, MIME);
            var target = pm.resolveActivity(install, PackageManager.MATCH_DEFAULT_ONLY | PackageManager.MATCH_SYSTEM_ONLY);
            if (target == null || target.activityInfo == null) throw new IOException("无系统安装程序");
            install.setComponent(new ComponentName(target.activityInfo.packageName, target.activityInfo.name));
            if (!candidate.renameTo(new File(a.getCacheDir(), "handoff-" + name)))
                throw new IOException("无法暂存内置包");
            install.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            a.startActivity(install);
            return "请在 Android 系统页面确认或取消。";
        } finally {
            candidate.delete();
        }
    }
}
