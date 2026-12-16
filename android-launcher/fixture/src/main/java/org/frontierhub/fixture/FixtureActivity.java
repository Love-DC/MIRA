package org.frontierhub.fixture;

import android.app.Activity;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.TextView;

public final class FixtureActivity extends Activity {
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        TextView label = new TextView(this);
        label.setGravity(Gravity.CENTER);
        label.setTextSize(22);
        label.setText("Platform Check\n独立测试应用已启动");
        setContentView(label);
    }
}
