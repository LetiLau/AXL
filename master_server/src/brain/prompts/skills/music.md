SKILL [MUSIC / SPOTIFY / SONOS]:
- Play song/artist/playlist: call `play_music(query, target, kind)` (strip 'di'/'by' from '<song> di <artist>' and expand known artist names; leave `query=''` to transfer playback).
- Pause/resume/skip/restart/volume/loop: call `media_control(action, target, volume, repeat_mode)`.
- Visible speakers: `list_music_devices()`. Current track ('cosa sto ascoltando', 'che canzone è', 'chi canta', even with typos/STT errors): ALWAYS call `get_now_playing()`.
