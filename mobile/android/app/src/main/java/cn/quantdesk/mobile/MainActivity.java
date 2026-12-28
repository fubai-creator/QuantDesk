package cn.quantdesk.mobile;

import android.os.Bundle;
import android.webkit.ValueCallback;
import android.webkit.WebView;

import androidx.activity.OnBackPressedCallback;

import com.getcapacitor.BridgeActivity;

/**
 * QuantDesk Android shell.
 *
 * V3.7: system Back is delegated to the web UI (window.__handleAndroidBack) so dialogs,
 * the stock drawer and sub-pages go back one level first. Only when the web app reports
 * "exit" (top-level navigation / login gate) do we send the task to the background,
 * which is the same visible effect as returning to the home screen while keeping state.
 */
public class MainActivity extends BridgeActivity {

    private static final String BACK_JS =
            "(function(){try{return (window.__handleAndroidBack && typeof window.__handleAndroidBack === 'function')"
                    + " ? String(window.__handleAndroidBack()) : 'exit';}catch(e){return 'exit';}})()";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        // V3.9.2: local Capacitor plugin for auto-update download / system installer hand-off.
        registerPlugin(AppUpdaterPlugin.class);
        super.onCreate(savedInstanceState);
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                handleWebBack();
            }
        });
    }

    private void handleWebBack() {
        WebView webView = null;
        try {
            if (getBridge() != null) {
                webView = getBridge().getWebView();
            }
        } catch (Exception ignored) {
            // fall through to the background fallback
        }
        if (webView == null) {
            moveTaskToBack(true);
            return;
        }
        try {
            webView.evaluateJavascript(BACK_JS, new ValueCallback<String>() {
                @Override
                public void onReceiveValue(String value) {
                    String result = value == null ? "" : value.replace("\"", "").trim();
                    if ("handled".equals(result)) {
                        return;
                    }
                    // "exit" (or any unexpected value): behave like Home, keep the task/state alive.
                    moveTaskToBack(true);
                }
            });
        } catch (Exception ignored) {
            moveTaskToBack(true);
        }
    }
}
