package org.frontierhub.fixture;

import android.app.Activity;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.UUID;

public final class FixtureActivity extends Activity {
    private static final String MARKER = "upgrade-marker";

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        SharedPreferences data = getSharedPreferences("preview-fixture", MODE_PRIVATE);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setGravity(Gravity.CENTER);
        int padding = (int) (16 * getResources().getDisplayMetrics().density);
        layout.setPadding(padding, padding, padding, padding);

        TextView version = new TextView(this);
        version.setGravity(Gravity.CENTER);
        version.setTextSize(22);
        version.setText("Platform Check\n独立测试应用已启动\n版本 " + installedVersion());
        layout.addView(version);

        TextView marker = new TextView(this);
        marker.setGravity(Gravity.CENTER);
        marker.setTextIsSelectable(true);
        layout.addView(marker);

        Button save = new Button(this);
        save.setText("写入本地测试标记");
        layout.addView(save);

        String saved = data.getString(MARKER, null);
        showMarker(marker, save, saved);
        save.setOnClickListener(view -> {
            String value = UUID.randomUUID().toString();
            if (data.edit().putString(MARKER, value).commit()) {
                showMarker(marker, save, value);
            } else {
                marker.setText("写入失败，未保存标记");
            }
        });
        setContentView(layout);
    }

    private static void showMarker(TextView label, Button save, String marker) {
        label.setText(marker == null ? "尚无本地标记" : "已保存标记：\n" + marker);
        save.setEnabled(marker == null);
    }

    @SuppressWarnings("deprecation")
    private String installedVersion() {
        try {
            PackageInfo info = getPackageManager().getPackageInfo(getPackageName(), 0);
            long code = Build.VERSION.SDK_INT >= 28 ? info.getLongVersionCode() : info.versionCode;
            return info.versionName + " (" + code + ")";
        } catch (PackageManager.NameNotFoundException ex) {
            return "未知";
        }
    }
}
