package com.parentlock;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.PowerManager;
import android.util.Log;

/**
 * Wakes the app every ~15 minutes even in Doze, so the phone keeps talking to the site
 * while the screen is off: sync, location, restart the service if the system killed it.
 */
public class WakeReceiver extends BroadcastReceiver {
    private static final long EVERY_MS = 15 * 60_000L;

    static void schedule(Context c) {
        try {
            AlarmManager am = c.getSystemService(AlarmManager.class);
            PendingIntent pi = PendingIntent.getBroadcast(c, 7, new Intent(c, WakeReceiver.class),
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, System.currentTimeMillis() + EVERY_MS, pi);
        } catch (Exception e) {
            Log.w(Policy.TAG, "schedule wake", e);
        }
    }

    /** Wakes the app exactly at the next rule change (sleep starts, limit runs out...), even in Doze. */
    static void scheduleExact(Context c, long at) {
        try {
            AlarmManager am = c.getSystemService(AlarmManager.class);
            PendingIntent pi = PendingIntent.getBroadcast(c, 8,
                    new Intent(c, WakeReceiver.class).putExtra("exact", true),
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            if (am.canScheduleExactAlarms()) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi);
            } else {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi);
            }
        } catch (Exception e) {
            Log.w(Policy.TAG, "schedule exact", e);
        }
    }

    @Override
    public void onReceive(Context c, Intent intent) {
        if (!intent.getBooleanExtra("exact", false)) schedule(c);
        if (!Policy.isOwner(c)) return;
        GuardService.start(c);
        PendingResult pr = goAsync();
        PowerManager.WakeLock wl = c.getSystemService(PowerManager.class)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "parentlock:wake");
        wl.acquire(60_000);
        new Thread(() -> {
            try {
                Enforcer.tick(c);
                Sync.locate(c);
                Sync.run(c);
            } catch (Exception e) {
                Log.w(Policy.TAG, "wake sync", e);
            } finally {
                if (wl.isHeld()) wl.release();
                pr.finish();
            }
        }).start();
    }
}
