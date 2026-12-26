package com.telspot.player;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.*;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.Settings;
import android.view.View;
import android.webkit.*;

public class MainActivity extends Activity {
    static MainActivity inst;
    WebView web;
    SharedPreferences sp;

    @SuppressLint({"SetJavaScriptEnabled", "BatteryLife"})
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        inst = this;
        sp = getSharedPreferences("ts", MODE_PRIVATE);
        getWindow().setStatusBarColor(Color.parseColor("#0b0818"));
        getWindow().setNavigationBarColor(Color.parseColor("#0b0818"));
        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#0b0818"));
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        s.setUserAgentString(s.getUserAgentString() + " TelSpotAndroid/1");
        CookieManager.getInstance().setAcceptCookie(true);
        web.addJavascriptInterface(new Bridge(), "TSNative");
        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame() && !v.getUrl().startsWith("file:")) v.loadUrl("file:///android_asset/setup.html?err=1");
            }
        });
        if (Build.VERSION.SDK_INT >= 33) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        open();
        // ask once to be exempt from battery optimisation so music keeps playing on aggressive phones
        try {
            PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
            if (!pm.isIgnoringBatteryOptimizations(getPackageName()) && !sp.getBoolean("asked", false)) {
                sp.edit().putBoolean("asked", true).apply();
                startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, android.net.Uri.parse("package:" + getPackageName())));
            }
        } catch (Exception ignored) {}
    }

    void open() {
        String u = sp.getString("url", null);
        web.loadUrl(u != null ? u : "file:///android_asset/setup.html");
    }

    void cmd(String c) { runOnUiThread(() -> web.evaluateJavascript("window.tsCmd&&tsCmd('" + c + "')", null)); }

    class Bridge {
        @JavascriptInterface public void connect(String link) {
            try {
                android.net.Uri u = android.net.Uri.parse(link);
                String origin = u.getScheme() + "://" + u.getAuthority() + "/";
                sp.edit().putString("url", origin).apply();
                runOnUiThread(() -> web.loadUrl(link));
            } catch (Exception e) { runOnUiThread(() -> web.loadUrl("file:///android_asset/setup.html?err=1")); }
        }
        @JavascriptInterface public void immersive(boolean on) {
            runOnUiThread(() -> {
                View d = getWindow().getDecorView();
                if (on) {
                    if (Build.VERSION.SDK_INT >= 28) getWindow().getAttributes().layoutInDisplayCutoutMode = android.view.WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
                    d.setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
                } else d.setSystemUiVisibility(View.SYSTEM_UI_FLAG_VISIBLE);
            });
        }
        @JavascriptInterface public void update(String title, String artist, boolean playing) {
            Intent i = new Intent(MainActivity.this, PlaybackService.class)
                .putExtra("title", title).putExtra("artist", artist).putExtra("playing", playing);
            if (Build.VERSION.SDK_INT >= 26) startForegroundService(i); else startService(i);
        }
    }

    @Override public void onBackPressed() {
        web.evaluateJavascript("window.tsBack?tsBack():false", v -> { if (!"true".equals(v)) backFallback(); });
    }
    void backFallback() {
        if (web.canGoBack() && !web.getUrl().equals(sp.getString("url", ""))) web.goBack(); else moveTaskToBack(true);
    }
    // deliberately NOT calling web.onPause(): the foreground service keeps audio alive in the background
    @Override protected void onDestroy() { if (inst == this) inst = null; super.onDestroy(); }
}
