package org.frontierhub.launcher;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.widget.Toast;

public final class FixtureInstallReceiver extends BroadcastReceiver {
    @Override @SuppressWarnings("deprecation")
    public void onReceive(Context context, Intent callback) {
        int id = callback.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1);
        if (!FixtureInstaller.DEMO.equals(context.getPackageName()) || id < 0
                || !(FixtureInstaller.DEMO + ".SESSION_RESULT").equals(callback.getAction())
                || !("frontier-preview://session/" + id).equals(callback.getDataString())) return;
        int status = callback.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        HubActivity activity = FixtureInstaller.foreground;
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            try {
                Intent confirmation = callback.getParcelableExtra(Intent.EXTRA_INTENT);
                if (id == FixtureInstaller.activeSession && activity != null && confirmation != null) {
                    activity.startActivity(confirmation);
                    return;
                }
            } catch (RuntimeException ignored) {
                // No background escalation or alternative installation path.
            }
            try { context.getPackageManager().getPackageInstaller().abandonSession(id); }
            catch (RuntimeException ignored) { }
        }
        if (id != FixtureInstaller.activeSession) return;
        FixtureInstaller.activeSession = -1;
        if (activity != null) {
            if (status != PackageInstaller.STATUS_SUCCESS)
                Toast.makeText(activity, "安装已取消或未完成。", Toast.LENGTH_SHORT).show();
            // Read platform package state again, never infer installation from the callback.
            activity.installResult();
        }
    }
}
