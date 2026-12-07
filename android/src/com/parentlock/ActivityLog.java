package com.parentlock;

import android.app.usage.UsageEvents;
import android.app.usage.UsageStatsManager;
import android.content.Context;
import android.os.PowerManager;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;

/**
 * Detailed activity for the parent's timeline: app sessions, screen-on periods, unlocks and
 * attempts to open a blocked app. Built from the system usage events.
 */
final class ActivityLog {
    static final String SCREEN = "__screen__";
    private static final long MERGE_GAP_MS = 30_000;
    private static final long MIN_SESSION_MS = 3_000;
    private static final long LOOKBACK_MS = 6 * 3600_000L; // to find the start of long sessions

    private ActivityLog() {}

    /**
     * Everything that ended (or is still going on) after {@code since}:
     * {"sessions": [[pkg, start, end], ...], "unlocks": [ts...], "attempts": [ts...]}
     */
    static JSONObject since(Context c, long since) throws JSONException {
        long now = System.currentTimeMillis();
        UsageStatsManager u = c.getSystemService(UsageStatsManager.class);
        UsageEvents ev = u.queryEvents(since - LOOKBACK_MS, now);
        List<long[]> raw = new ArrayList<>();      // [pkgIndex, start, end]
        List<String> pkgs = new ArrayList<>();
        Map<String, Long> open = new HashMap<>();  // pkg/class -> resumed at
        JSONArray unlocks = new JSONArray(), attempts = new JSONArray();
        Long screenOn = null;

        if (ev != null) {
            UsageEvents.Event e = new UsageEvents.Event();
            while (ev.hasNextEvent()) {
                ev.getNextEvent(e);
                long t = e.getTimeStamp();
                String pkg = e.getPackageName();
                String key = pkg + "/" + e.getClassName();
                switch (e.getEventType()) {
                    case UsageEvents.Event.ACTIVITY_RESUMED:
                        if (!open.containsKey(key)) open.put(key, t);
                        if ("android".equals(pkg) && e.getClassName() != null
                                && e.getClassName().contains("Suspended") && t >= since) attempts.put(t);
                        break;
                    case UsageEvents.Event.ACTIVITY_PAUSED:
                    case UsageEvents.Event.ACTIVITY_STOPPED: {
                        Long s = open.remove(key);
                        if (s != null) add(raw, pkgs, pkg, s, t);
                        break;
                    }
                    case UsageEvents.Event.SCREEN_INTERACTIVE:
                        screenOn = t;
                        break;
                    case UsageEvents.Event.SCREEN_NON_INTERACTIVE:
                    case UsageEvents.Event.DEVICE_SHUTDOWN:
                        closeAll(open, raw, pkgs, t);
                        if (screenOn != null) add(raw, pkgs, SCREEN, screenOn, t);
                        screenOn = null;
                        break;
                    case UsageEvents.Event.KEYGUARD_HIDDEN:
                        if (t >= since) unlocks.put(t);
                        break;
                    default:
                        break;
                }
            }
        }
        if (c.getSystemService(PowerManager.class).isInteractive()) {
            closeAll(open, raw, pkgs, now);
            add(raw, pkgs, SCREEN, screenOn != null ? screenOn : Math.max(since, now - 60_000), now);
        }

        // merge back-to-back sessions of the same app
        raw.sort((a, b) -> Long.compare(a[1], b[1]));
        List<long[]> merged = new ArrayList<>();
        Map<Long, long[]> lastByPkg = new HashMap<>();
        for (long[] r : raw) {
            long[] last = lastByPkg.get(r[0]);
            if (last != null && r[1] - last[2] <= MERGE_GAP_MS) {
                last[2] = Math.max(last[2], r[2]);
            } else {
                long[] copy = r.clone();
                merged.add(copy);
                lastByPkg.put(r[0], copy);
            }
        }
        JSONArray sessions = new JSONArray();
        for (long[] m : merged) {
            if (m[2] < since || m[2] - m[1] < MIN_SESSION_MS) continue;
            sessions.put(new JSONArray().put(pkgs.get((int) m[0])).put(m[1]).put(m[2]));
        }
        return new JSONObject().put("sessions", sessions).put("unlocks", unlocks).put("attempts", attempts);
    }

    private static void add(List<long[]> raw, List<String> pkgs, String pkg, long s, long e) {
        if (e <= s) return;
        int i = pkgs.indexOf(pkg);
        if (i < 0) { pkgs.add(pkg); i = pkgs.size() - 1; }
        raw.add(new long[]{i, s, e});
    }

    private static void closeAll(Map<String, Long> open, List<long[]> raw, List<String> pkgs, long t) {
        for (Iterator<Map.Entry<String, Long>> it = open.entrySet().iterator(); it.hasNext(); ) {
            Map.Entry<String, Long> en = it.next();
            String key = en.getKey();
            add(raw, pkgs, key.substring(0, key.indexOf('/')), en.getValue(), t);
            it.remove();
        }
    }
}
