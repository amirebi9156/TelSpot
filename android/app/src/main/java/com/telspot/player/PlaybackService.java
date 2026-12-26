package com.telspot.player;

import android.app.*;
import android.content.*;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.os.*;

public class PlaybackService extends Service {
    static final String CH = "telspot_play";
    MediaSession ms;
    PowerManager.WakeLock wl;
    String title = "Tel Spot", artist = "";
    boolean playing;

    @Override public void onCreate() {
        super.onCreate();
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel c = new NotificationChannel(CH, "Playback", NotificationManager.IMPORTANCE_LOW);
            c.setShowBadge(false);
            nm.createNotificationChannel(c);
        }
        ms = new MediaSession(this, "TelSpot");
        ms.setCallback(new MediaSession.Callback() {
            @Override public void onPlay() { send("play"); }
            @Override public void onPause() { send("pause"); }
            @Override public void onSkipToNext() { send("next"); }
            @Override public void onSkipToPrevious() { send("prev"); }
        });
        ms.setActive(true);
        PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        wl = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "telspot:play");
    }

    void send(String c) { if (MainActivity.inst != null) MainActivity.inst.cmd(c); }

    @Override public int onStartCommand(Intent i, int f, int id) {
        if (i != null && i.hasExtra("action")) {
            String a = i.getStringExtra("action");
            send(a);
            if (a.equals("play")) playing = true; else if (a.equals("pause")) playing = false;
        } else if (i != null) {
            title = i.getStringExtra("title"); artist = i.getStringExtra("artist"); playing = i.getBooleanExtra("playing", false);
        }
        refresh();
        return START_NOT_STICKY;
    }

    PendingIntent act(String a, int code) {
        Intent i = new Intent(this, PlaybackService.class).putExtra("action", a);
        return PendingIntent.getService(this, code, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    void refresh() {
        ms.setMetadata(new android.media.MediaMetadata.Builder()
            .putString(android.media.MediaMetadata.METADATA_KEY_TITLE, title)
            .putString(android.media.MediaMetadata.METADATA_KEY_ARTIST, artist).build());
        ms.setPlaybackState(new PlaybackState.Builder()
            .setActions(PlaybackState.ACTION_PLAY | PlaybackState.ACTION_PAUSE | PlaybackState.ACTION_SKIP_TO_NEXT | PlaybackState.ACTION_SKIP_TO_PREVIOUS)
            .setState(playing ? PlaybackState.STATE_PLAYING : PlaybackState.STATE_PAUSED, PlaybackState.PLAYBACK_POSITION_UNKNOWN, 1f).build());
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, CH) : new Notification.Builder(this);
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        b.setSmallIcon(android.R.drawable.ic_media_play).setContentTitle(title).setContentText(artist)
            .setContentIntent(open).setOngoing(playing).setOnlyAlertOnce(true).setVisibility(Notification.VISIBILITY_PUBLIC)
            .addAction(android.R.drawable.ic_media_previous, "Prev", act("prev", 1))
            .addAction(playing ? android.R.drawable.ic_media_pause : android.R.drawable.ic_media_play, playing ? "Pause" : "Play", act(playing ? "pause" : "play", 2))
            .addAction(android.R.drawable.ic_media_next, "Next", act("next", 3))
            .setStyle(new Notification.MediaStyle().setMediaSession(ms.getSessionToken()).setShowActionsInCompactView(0, 1, 2));
        Notification n = b.build();
        if (Build.VERSION.SDK_INT >= 29) startForeground(7, n, android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
        else startForeground(7, n);
        if (playing && !wl.isHeld()) wl.acquire(6 * 60 * 60 * 1000L);
        if (!playing && wl.isHeld()) wl.release();
        if (!playing && Build.VERSION.SDK_INT >= 24) stopForeground(Service.STOP_FOREGROUND_DETACH);
    }

    @Override public void onDestroy() { if (wl.isHeld()) wl.release(); ms.release(); super.onDestroy(); }
    @Override public IBinder onBind(Intent i) { return null; }
}
