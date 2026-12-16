package org.frontierhub.launcher;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;

public final class FixtureApkProvider extends ContentProvider {
    @Override public boolean onCreate() { return true; }
    private File file(Uri uri) {
        String path = uri.getEncodedPath();
        if (!"content".equals(uri.getScheme()) || !("fixture-1.apk".equals(uri.getLastPathSegment()) && "/fixture-1.apk".equals(path)
                || "fixture-2.apk".equals(uri.getLastPathSegment()) && "/fixture-2.apk".equals(path))
                || uri.getQuery() != null || uri.getFragment() != null) throw new IllegalArgumentException("Fixture only");
        return new File(getContext().getCacheDir(), "handoff-" + uri.getLastPathSegment());
    }
    @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (!"r".equals(mode)) throw new FileNotFoundException("Read only");
        return ParcelFileDescriptor.open(file(uri), ParcelFileDescriptor.MODE_READ_ONLY);
    }
    @Override public String getType(Uri uri) { file(uri); return FixtureInstaller.MIME; }
    @Override public Cursor query(Uri uri, String[] cols, String selection, String[] args, String order) {
        File f = file(uri);
        if (cols == null) cols = new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        MatrixCursor c = new MatrixCursor(cols);
        Object[] values = new Object[cols.length];
        for (int i = 0; i < cols.length; i++) {
            if (OpenableColumns.DISPLAY_NAME.equals(cols[i])) values[i] = uri.getLastPathSegment();
            if (OpenableColumns.SIZE.equals(cols[i])) values[i] = f.length();
        }
        c.addRow(values);
        return c;
    }
    @Override public Uri insert(Uri u, ContentValues v) { throw new UnsupportedOperationException(); }
    @Override public int delete(Uri u, String s, String[] a) { throw new UnsupportedOperationException(); }
    @Override public int update(Uri u, ContentValues v, String s, String[] a) { throw new UnsupportedOperationException(); }
}
