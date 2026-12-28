package cn.quantdesk.mobile;

import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;

import androidx.core.content.FileProvider;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * QuantDesk V3.9.2 in-app Android updater.
 *
 * Standard Android does not allow a normal app to silently replace itself. This plugin implements
 * the strongest safe flow available without device-owner/root privileges:
 *   1. getInfo()  - installed versionCode/versionName
 *   2. download() - background download into app-private files/updates, SHA-256 + size verified
 *   3. install()  - opens the system package installer via FileProvider. Android shows its own
 *                   "update app?" confirmation and enforces that the APK is signed with the same
 *                   certificate as the installed app. Unknown-source permission is requested once.
 *
 * The JS layer only obtains the manifest over HTTPS from the QuantDesk server; the APK checksum is
 * verified here before the installer is ever invoked.
 */
@CapacitorPlugin(name = "AppUpdater")
public class AppUpdaterPlugin extends Plugin {

    private static final int CONNECT_TIMEOUT_MS = 20_000;
    private static final int READ_TIMEOUT_MS = 120_000;
    private static final long MAX_APK_BYTES = 200L * 1024L * 1024L; // hard safety cap
    private static final char[] HEX = "0123456789abcdef".toCharArray();
    private final AtomicBoolean downloading = new AtomicBoolean(false);

    @PluginMethod
    public void getInfo(PluginCall call) {
        try {
            Context ctx = getContext();
            PackageInfo info = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0);
            long code = Build.VERSION.SDK_INT >= 28 ? info.getLongVersionCode() : info.versionCode;
            JSObject ret = new JSObject();
            ret.put("versionCode", code);
            ret.put("versionName", info.versionName == null ? "" : info.versionName);
            ret.put("packageName", ctx.getPackageName());
            call.resolve(ret);
        } catch (Exception e) {
            call.reject("无法读取当前应用版本：" + safeMessage(e));
        }
    }

    @PluginMethod
    public void download(PluginCall call) {
        final String urlText = call.getString("url", "");
        final String expectedSha = lower(call.getString("sha256", ""));
        final Integer versionCodeBoxed = call.getInt("versionCode", 0);
        final int versionCode = versionCodeBoxed == null ? 0 : versionCodeBoxed;
        final long expectedSize = call.getData() == null ? 0L : parseLong(call.getData().opt("size"), 0L);
        if (urlText == null || urlText.trim().isEmpty()) {
            call.reject("缺少更新包下载地址");
            return;
        }
        if (versionCode <= 0) {
            call.reject("缺少有效的 versionCode");
            return;
        }
        if (expectedSha == null || !expectedSha.matches("[0-9a-f]{64}")) {
            call.reject("更新清单缺少有效的 SHA-256 校验值");
            return;
        }
        if (!downloading.compareAndSet(false, true)) {
            call.reject("已有更新包正在下载，请稍候");
            return;
        }
        final File updateDir = new File(getContext().getFilesDir(), "updates");
        if (!updateDir.exists() && !updateDir.mkdirs()) {
            downloading.set(false);
            call.reject("无法创建更新目录");
            return;
        }
        final File target = new File(updateDir, "QuantDesk-" + versionCode + ".apk");
        final File part = new File(updateDir, "QuantDesk-" + versionCode + ".apk.part");
        final JSObject progressEvent = new JSObject();
        progressEvent.put("versionCode", versionCode);

        new Thread(() -> {
            HttpURLConnection conn = null;
            try {
                // Reuse a previously verified download (e.g. the user postponed installation).
                if (target.isFile() && target.length() > 0) {
                    String existingSha = sha256Hex(target);
                    if (existingSha.equalsIgnoreCase(expectedSha) && (expectedSize <= 0 || target.length() == expectedSize)) {
                        JSObject ret = new JSObject();
                        ret.put("path", target.getAbsolutePath());
                        ret.put("bytes", target.length());
                        ret.put("sha256", existingSha);
                        ret.put("cached", true);
                        call.resolve(ret);
                        return;
                    }
                    //noinspection ResultOfMethodCallIgnored
                    target.delete();
                }
                if (part.exists()) {
                    //noinspection ResultOfMethodCallIgnored
                    part.delete();
                }
                URL url = new URL(urlText.trim());
                String protocol = url.getProtocol();
                if (!"https".equalsIgnoreCase(protocol) && !"http".equalsIgnoreCase(protocol)) {
                    throw new IOException("不支持的下载协议");
                }
                conn = (HttpURLConnection) url.openConnection();
                conn.setConnectTimeout(CONNECT_TIMEOUT_MS);
                conn.setReadTimeout(READ_TIMEOUT_MS);
                conn.setInstanceFollowRedirects(true);
                conn.setRequestProperty("Accept", "application/octet-stream");
                conn.setRequestProperty("User-Agent", "QuantDeskUpdater/" + versionCode);
                int status = conn.getResponseCode();
                if (status != HttpURLConnection.HTTP_OK) {
                    throw new IOException("服务器返回 HTTP " + status);
                }
                long total = conn.getContentLengthLong();
                if (total <= 0 && expectedSize > 0) total = expectedSize;
                if (total > MAX_APK_BYTES) throw new IOException("更新包异常过大");
                if (expectedSize > 0 && conn.getContentLengthLong() > 0 && conn.getContentLengthLong() != expectedSize) {
                    throw new IOException("更新包大小与清单不一致");
                }
                MessageDigest md = MessageDigest.getInstance("SHA-256");
                long loaded = 0;
                int lastPct = -1;
                byte[] buf = new byte[64 * 1024];
                try (InputStream in = conn.getInputStream(); FileOutputStream out = new FileOutputStream(part)) {
                    int n;
                    while ((n = in.read(buf)) != -1) {
                        out.write(buf, 0, n);
                        md.update(buf, 0, n);
                        loaded += n;
                        if (loaded > MAX_APK_BYTES) throw new IOException("更新包超过安全大小上限");
                        int pct = total > 0 ? (int) Math.min(100, (loaded * 100L) / total) : -1;
                        if (pct >= 0 && pct >= lastPct + 5) {
                            lastPct = pct;
                            progressEvent.put("loaded", loaded);
                            progressEvent.put("total", total);
                            progressEvent.put("percent", pct);
                            try { notifyListeners("downloadProgress", progressEvent); } catch (Exception ignored) { /* UI progress is optional */ }
                        }
                    }
                }
                String actualSha = toHex(md.digest());
                if (!actualSha.equalsIgnoreCase(expectedSha)) {
                    //noinspection ResultOfMethodCallIgnored
                    part.delete();
                    throw new IOException("更新包校验失败（SHA-256 不匹配），已丢弃");
                }
                if (expectedSize > 0 && loaded != expectedSize) {
                    //noinspection ResultOfMethodCallIgnored
                    part.delete();
                    throw new IOException("更新包大小与清单不一致，已丢弃");
                }
                if (target.exists()) {
                    //noinspection ResultOfMethodCallIgnored
                    target.delete();
                }
                if (!part.renameTo(target)) {
                    throw new IOException("无法保存更新包");
                }
                progressEvent.put("loaded", loaded);
                progressEvent.put("total", loaded);
                progressEvent.put("percent", 100);
                try { notifyListeners("downloadProgress", progressEvent); } catch (Exception ignored) { /* UI progress is optional */ }
                JSObject ret = new JSObject();
                ret.put("path", target.getAbsolutePath());
                ret.put("bytes", loaded);
                ret.put("sha256", actualSha);
                ret.put("cached", false);
                call.resolve(ret);
            } catch (Exception e) {
                try {
                    if (part.exists()) {
                        //noinspection ResultOfMethodCallIgnored
                        part.delete();
                    }
                } catch (Exception ignored) {
                    // best-effort cleanup
                }
                call.reject("下载更新失败：" + safeMessage(e));
            } finally {
                if (conn != null) conn.disconnect();
                downloading.set(false);
            }
        }, "QuantDeskUpdater").start();
    }

    @PluginMethod
    public void install(PluginCall call) {
        final String path = call.getString("path", "");
        try {
            if (path == null || path.trim().isEmpty()) {
                call.reject("缺少更新包路径");
                return;
            }
            Context ctx = getContext();
            File updateDir = new File(ctx.getFilesDir(), "updates");
            File apk = new File(path);
            String updatePrefix = updateDir.getCanonicalPath() + File.separator;
            // Never install arbitrary files: only APKs inside our app-private update directory.
            if (!apk.getCanonicalPath().startsWith(updatePrefix) || !apk.getCanonicalPath().endsWith(".apk") || !apk.isFile()) {
                call.reject("更新包路径无效或文件不存在");
                return;
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !ctx.getPackageManager().canRequestPackageInstalls()) {
                Intent settingsIntent = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + ctx.getPackageName()));
                settingsIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                try {
                    ctx.startActivity(settingsIntent);
                } catch (Exception first) {
                    Intent fallback = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + ctx.getPackageName()));
                    fallback.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    ctx.startActivity(fallback);
                }
                JSObject ret = new JSObject();
                ret.put("started", false);
                ret.put("needsPermission", true);
                call.resolve(ret);
                return;
            }
            Uri uri = FileProvider.getUriForFile(ctx, ctx.getPackageName() + ".fileprovider", apk);
            Intent intent = new Intent(Intent.ACTION_VIEW);
            intent.setDataAndType(uri, "application/vnd.android.package-archive");
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            intent.setClipData(ClipData.newRawUri("apk", uri));
            ctx.startActivity(intent);
            JSObject ret = new JSObject();
            ret.put("started", true);
            ret.put("needsPermission", false);
            call.resolve(ret);
        } catch (Exception e) {
            call.reject("无法打开系统安装器：" + safeMessage(e));
        }
    }

    private static String safeMessage(Exception e) {
        String msg = e.getMessage();
        return msg == null || msg.trim().isEmpty() ? e.getClass().getSimpleName() : msg;
    }

    private static String lower(String value) {
        return value == null ? "" : value.trim().toLowerCase(Locale.ROOT);
    }

    private static long parseLong(Object value, long fallback) {
        if (value instanceof Number) return ((Number) value).longValue();
        if (value != null) {
            try {
                return Long.parseLong(String.valueOf(value).trim());
            } catch (NumberFormatException ignored) {
                // fall through
            }
        }
        return fallback;
    }

    private static String sha256Hex(File file) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        try (InputStream in = new java.io.FileInputStream(file)) {
            byte[] buf = new byte[64 * 1024];
            int n;
            while ((n = in.read(buf)) != -1) md.update(buf, 0, n);
        }
        return toHex(md.digest());
    }

    private static String toHex(byte[] bytes) {
        StringBuilder sb = new StringBuilder(bytes.length * 2);
        for (byte b : bytes) {
            sb.append(HEX[(b >> 4) & 0x0F]).append(HEX[b & 0x0F]);
        }
        return sb.toString();
    }
}
