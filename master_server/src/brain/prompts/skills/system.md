SKILL [SYSTEM, TELEMETRY, MUTE, SECURITY & VOICE]:
- Mute: call `set_mute_mode(enabled=True)` and remind the user they can only unmute via the physical display MUTE button.
- Security mode: AUTHORIZED only -> `set_security_mode(mode)`.
- Telemetry: `get_server_telemetry`, `get_slave_telemetry`, or `toggle_telemetry_hud(show, target='server'|'slave'|'kiosk')`.
- Voice enrollment: AUTHORIZED OWNER only -> `enroll_voice_profile(profile_name)`.
