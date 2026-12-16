package com.axl.kiosk

import android.app.AlarmManager
import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.provider.AlarmClock
import android.provider.CalendarContract
import android.util.Log
import android.view.KeyEvent
import org.json.JSONObject

object IntentExecutor {
    private const val TAG = "AXL-IntentExecutor"

    fun execute(context: Context, commandJson: JSONObject): Boolean {
        return try {
            val action = commandJson.optString("action", "").lowercase()
            when (action) {
                "set_volume" -> {
                    val volumePct = commandJson.optInt("volume", 50)
                    setMediaVolume(context, volumePct)
                    true
                }
                "media_control" -> {
                    val cmd = commandJson.optString("command", "play_pause").lowercase()
                    handleMediaControl(context, cmd)
                    true
                }
                "open_spotify" -> {
                    val query = commandJson.optString("query", "")
                    val uri = commandJson.optString("uri", "")
                    val autoPlay = commandJson.optBoolean("auto_play", false)
                    openSpotify(context, query, uri, autoPlay)
                    true
                }
                "open_app" -> {
                    val pkg = commandJson.optString("package_name", "")
                    openAppByPackage(context, pkg)
                    true
                }
                "set_timer" -> {
                    val seconds = commandJson.optInt("seconds", 60)
                    val message = commandJson.optString("message", "Timer A-X-L")
                    setTimer(context, seconds, message)
                    true
                }
                "set_alarm" -> {
                    val hour = commandJson.optInt("hour", 8)
                    val minutes = commandJson.optInt("minutes", 0)
                    val message = commandJson.optString("message", "Sveglia A-X-L")
                    setAlarm(context, hour, minutes, message)
                    true
                }
                "add_calendar_event" -> {
                    val title = commandJson.optString("title", "Nuovo Evento A-X-L")
                    val description = commandJson.optString("description", "")
                    val beginTime = commandJson.optLong("begin_time", System.currentTimeMillis() + 3600000L)
                    val endTime = commandJson.optLong("end_time", beginTime + 3600000L)
                    addCalendarEvent(context, title, description, beginTime, endTime)
                    true
                }
                else -> {
                    Log.w(TAG, "Unknown intent action: $action")
                    false
                }
            }
        } catch (e: Exception) {
            Log.e(TAG, "Error executing intent: ${e.message}", e)
            false
        }
    }

    private fun setMediaVolume(context: Context, volumePct: Int) {
        val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return
        val maxVol = audioManager.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        val clampedPct = volumePct.coerceIn(0, 100)
        val targetVol = (clampedPct * maxVol) / 100
        audioManager.setStreamVolume(AudioManager.STREAM_MUSIC, targetVol, AudioManager.FLAG_SHOW_UI)
        Log.i(TAG, "Media volume set to $clampedPct% ($targetVol/$maxVol)")
    }

    private fun handleMediaControl(context: Context, command: String) {
        when (command) {
            "volume_up" -> adjustMediaVolume(context, AudioManager.ADJUST_RAISE)
            "volume_down" -> adjustMediaVolume(context, AudioManager.ADJUST_LOWER)
            "mute" -> adjustMediaVolume(context, AudioManager.ADJUST_MUTE)
            "unmute" -> adjustMediaVolume(context, AudioManager.ADJUST_UNMUTE)
            else -> sendMediaKeyEvent(context, command)
        }
    }

    private fun adjustMediaVolume(context: Context, direction: Int) {
        val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return
        audioManager.adjustStreamVolume(
            AudioManager.STREAM_MUSIC,
            direction,
            AudioManager.FLAG_SHOW_UI
        )
        val currentVol = audioManager.getStreamVolume(AudioManager.STREAM_MUSIC)
        val maxVol = audioManager.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        Log.i(TAG, "Adjusted media volume (dir=$direction): $currentVol/$maxVol")
    }

    private fun sendMediaKeyEvent(context: Context, command: String) {
        val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return
        val keyCode = when (command) {
            "play" -> KeyEvent.KEYCODE_MEDIA_PLAY
            "pause" -> KeyEvent.KEYCODE_MEDIA_PAUSE
            "stop" -> KeyEvent.KEYCODE_MEDIA_STOP
            "next" -> KeyEvent.KEYCODE_MEDIA_NEXT
            "prev", "previous" -> KeyEvent.KEYCODE_MEDIA_PREVIOUS
            else -> KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE
        }
        audioManager.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, keyCode))
        audioManager.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, keyCode))
        Log.i(TAG, "Dispatched media key code: $keyCode ($command)")
    }

    private fun openSpotify(context: Context, query: String, uri: String = "", autoPlay: Boolean = false) {
        val spotifyPkg = "com.spotify.music"
        val intent = when {
            uri.isNotBlank() -> {
                Intent(Intent.ACTION_VIEW, Uri.parse(uri)).apply {
                    setPackage(spotifyPkg)
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK
                }
            }
            autoPlay && query.isNotBlank() -> {
                // Ask Android/Spotify directly to search and start playback locally
                Intent(android.provider.MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH).apply {
                    setPackage(spotifyPkg)
                    putExtra(android.app.SearchManager.QUERY, query)
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK
                }
            }
            query.isNotBlank() -> {
                Intent(Intent.ACTION_VIEW, Uri.parse("spotify:search:${Uri.encode(query)}")).apply {
                    setPackage(spotifyPkg)
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK
                }
            }
            else -> {
                context.packageManager.getLaunchIntentForPackage(spotifyPkg)?.apply {
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK
                } ?: Intent(Intent.ACTION_VIEW, Uri.parse("https://open.spotify.com")).apply {
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK
                }
            }
        }

        try {
            context.startActivity(intent)
        } catch (e: Exception) {
            Log.w(TAG, "Primary Spotify intent failed (${e.message}), trying generic fallback.")
            val fallback = Intent(Intent.ACTION_VIEW, Uri.parse(
                if (uri.isNotBlank()) uri else "https://open.spotify.com"
            )).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK
            }
            context.startActivity(fallback)
        }

        if (autoPlay) {
            val handler = android.os.Handler(android.os.Looper.getMainLooper())
            if (uri.isNotBlank()) {
                // Dispatch a delayed media play key event in case Spotify opens paused on the URI
                handler.postDelayed({
                    sendMediaKeyEvent(context, "play")
                }, 1400L)
            }
            // Bring A-X-L Kiosk UI back to foreground automatically after Spotify initializes
            handler.postDelayed({
                try {
                    val returnIntent = Intent(context, MainActivity::class.java).apply {
                        flags = Intent.FLAG_ACTIVITY_NEW_TASK or
                            Intent.FLAG_ACTIVITY_REORDER_TO_FRONT or
                            Intent.FLAG_ACTIVITY_SINGLE_TOP
                    }
                    context.startActivity(returnIntent)
                    Log.i(TAG, "Returned A-X-L MainActivity to foreground after Spotify launch.")
                } catch (e: Exception) {
                    Log.w(TAG, "Could not return MainActivity to foreground: ${e.message}")
                }
            }, 2200L)
        }

        Log.i(TAG, "Launched Spotify (query: '$query', uri: '$uri', autoPlay: $autoPlay)")
    }

    private fun openAppByPackage(context: Context, packageName: String) {
        if (packageName.isBlank()) return
        val launchIntent = context.packageManager.getLaunchIntentForPackage(packageName)
        if (launchIntent != null) {
            launchIntent.flags = Intent.FLAG_ACTIVITY_NEW_TASK
            context.startActivity(launchIntent)
            Log.i(TAG, "Launched application: $packageName")
        } else {
            Log.w(TAG, "Package not found: $packageName")
        }
    }

    private fun setTimer(context: Context, seconds: Int, message: String) {
        val intent = Intent(AlarmClock.ACTION_SET_TIMER).apply {
            putExtra(AlarmClock.EXTRA_LENGTH, seconds)
            putExtra(AlarmClock.EXTRA_MESSAGE, message)
            putExtra(AlarmClock.EXTRA_SKIP_UI, false)
            flags = Intent.FLAG_ACTIVITY_NEW_TASK
        }
        context.startActivity(intent)
        Log.i(TAG, "Set timer for $seconds seconds: '$message'")
    }

    private fun setAlarm(context: Context, hour: Int, minutes: Int, message: String) {
        val intent = Intent(AlarmClock.ACTION_SET_ALARM).apply {
            putExtra(AlarmClock.EXTRA_HOUR, hour)
            putExtra(AlarmClock.EXTRA_MINUTES, minutes)
            putExtra(AlarmClock.EXTRA_MESSAGE, message)
            putExtra(AlarmClock.EXTRA_SKIP_UI, false)
            flags = Intent.FLAG_ACTIVITY_NEW_TASK
        }
        context.startActivity(intent)
        Log.i(TAG, "Set alarm for $hour:$minutes - '$message'")
    }

    private fun addCalendarEvent(context: Context, title: String, description: String, beginTime: Long, endTime: Long) {
        val intent = Intent(Intent.ACTION_INSERT).apply {
            data = CalendarContract.Events.CONTENT_URI
            putExtra(CalendarContract.Events.TITLE, title)
            putExtra(CalendarContract.Events.DESCRIPTION, description)
            putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, beginTime)
            putExtra(CalendarContract.EXTRA_EVENT_END_TIME, endTime)
            flags = Intent.FLAG_ACTIVITY_NEW_TASK
        }
        context.startActivity(intent)
        Log.i(TAG, "Launched Calendar intent for '$title' ($beginTime - $endTime)")
    }
}
