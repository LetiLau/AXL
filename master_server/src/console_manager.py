"""
A-X-L Server Admin Console (Minecraft-style Terminal REPL)
Runs as an interactive command-line interface in the Master Server terminal.
Allows full administrative control with direct root privileges (bypassing biometric guards).
Supports commands and subcommands in both English and Italian aliases.
"""

import asyncio
import datetime
import logging
import os
import platform
import sys
import threading
import time
from typing import Any, Optional

import httpx
import psutil

from task_manager import task_manager
from tts_engine import detect_language
from commands import (
    get_now_playing,
    get_random_dog_sound,
    list_music_devices,
    media_control,
    play_music,
    set_offline_only_mode,
)
from logging_utils import make_colored_print
from spotify_controller import spotify_controller

logger = logging.getLogger("AXL-Console")
print = make_colored_print()


class ConsoleManager:
    """Manages the background interactive REPL for Master Server administration."""

    def __init__(self, stream_manager: Any, loop: asyncio.AbstractEventLoop):
        self.stream_manager = stream_manager
        self.loop = loop
        self.running = False
        self._thread: Optional[threading.Thread] = None

    def start(self):
        """Starts the console reader thread if running in an interactive environment."""
        if self.running:
            return
        self.running = True
        self._thread = threading.Thread(target=self._console_loop, name="AXL-AdminConsole", daemon=True)
        self._thread.start()
        logger.info("[AXL-Console] Admin REPL interactive thread started.")

    def stop(self):
        self.running = False

    def _console_loop(self):
        """Background thread reading from sys.stdin."""
        if not sys.stdin:
            return

        # Short pause so server startup banners print first
        import time
        time.sleep(1.0)

        print("\n" + "=" * 72)
        print(f" [AXL-CONSOLE] Server Admin Terminal Active (PID: {os.getpid()} | OS: {platform.system()})")
        print(" Type /help for available admin commands. (Admin privileges enabled)")
        print("=" * 72 + "\n", flush=True)

        while self.running:
            try:
                line = sys.stdin.readline()
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue

                if line.startswith("/"):
                    asyncio.run_coroutine_threadsafe(
                        self.handle_command(line),
                        self.loop,
                    )
                else:
                    # Regular text without leading slash -> send as /ask query
                    asyncio.run_coroutine_threadsafe(
                        self.handle_command(f"/ask {line}"),
                        self.loop,
                    )
            except Exception as e:
                logger.debug(f"[AXL-Console] Stdin read exception: {e}")
                break

    async def handle_command(self, raw_cmd: str):
        """Dispatches an admin slash command on the asyncio event loop."""
        parts = raw_cmd.strip().split(maxsplit=1)
        cmd_name = parts[0].lower()
        args_str = parts[1].strip() if len(parts) > 1 else ""

        try:
            # For actionable admin commands, broadcast terminal admin identity to Visor HUD
            if cmd_name not in [
                "/help", "/h", "/?", "/aiuto", "/clear", "/cls", "/status", "/info", "/stato",
                "/stranger_test", "/stranger", "/test_stranger",
            ]:
                await self.stream_manager.broadcast_ui({
                    "type": "AUTH_EVENT",
                    "identity": "ADMIN_TERMINAL",
                    "score": 1.0,
                    "authorized": True,
                })

            # 1. HELP
            if cmd_name in ["/help", "/h", "/?", "/aiuto"]:
                self._print_help()

            # 2. SPEAK / ANSWER (with auto-detect and optional --en / --it language flags)
            elif cmd_name in ["/speak", "/say", "/answer", "/parla", "/rispondi"]:
                await self._handle_speak_command(args_str)

            # 3. ASK A-X-L (Unified Two-Tier Processing: Fast Path -> Gemini Fallback)
            elif cmd_name in ["/ask", "/query", "/q", "/chiedi", "/domanda"]:
                if not args_str:
                    print("[Console] Usage: /ask <query for A-X-L>")
                    return
                print(f"[Console -> A-X-L]: \"{args_str}\"")
                sec_mode = self.stream_manager.verifier.security_mode if self.stream_manager.verifier else "friendly"
                cmd_lang = detect_language(args_str)
                printed_reply = False

                def _print_reply_now(r: str):
                    nonlocal printed_reply
                    if not printed_reply:
                        print(f"[A-X-L Reply]: {r}", flush=True)
                        printed_reply = True

                reply = await self.stream_manager.process_text_command(
                    transcript=args_str,
                    identity="ADMIN_TERMINAL",
                    is_authorized=True,
                    sec_mode=sec_mode,
                    sim_score=1.0,
                    lang=cmd_lang,
                    on_reply_ready=_print_reply_now,
                )
                if not printed_reply and reply:
                    print(f"[A-X-L Reply]: {reply}", flush=True)

            # 3b. STRANGER TEST SIMULATION (Simulate unauthorized speaker in RESTRICT/PARANOID mode)
            elif cmd_name in ["/stranger_test", "/stranger", "/test_stranger"]:
                await self._handle_stranger_test_command(args_str)

            # 4. SECURITY MODE
            elif cmd_name in ["/mode", "/security", "/modalita", "/sicurezza"]:
                target_mode = args_str.lower().strip()
                # Italian alias mapping
                mode_map = {
                    "amichevole": "friendly", "amico": "friendly", "aperta": "friendly", "friendly": "friendly",
                    "restrittiva": "restrict", "sicura": "restrict", "restrict": "restrict",
                    "paranoica": "paranoid", "massima": "paranoid", "paranoid": "paranoid"
                }
                resolved_mode = mode_map.get(target_mode, target_mode)
                if resolved_mode not in ["friendly", "restrict", "paranoid"]:
                    print("[Console] Usage: /mode <friendly | restrict | paranoid>")
                    return
                await self.stream_manager.handle_telemetry_event({
                    "type": "SECURITY_MODE",
                    "mode": resolved_mode,
                })
                print(f"[Console] Security mode updated to: {resolved_mode.upper()}")

            # 5. MUTE / UNMUTE
            elif cmd_name in ["/mute", "/muto"]:
                is_en = (cmd_name == "/mute")
                req_text = "go on mute" if is_en else "vai in muto"
                reply = await self.stream_manager.process_text_command(
                    req_text,
                    identity="ADMIN_TERMINAL",
                    is_authorized=True,
                    sim_score=1.0,
                    lang="en" if is_en else "it",
                )
                print(f"[Console] {reply}")

            elif cmd_name in ["/unmute", "/smuta"]:
                self.stream_manager.is_muted = False
                await self.stream_manager.broadcast_ui({"type": "MUTE_STATE", "muted": False})
                is_en = (cmd_name == "/unmute")
                sfx = get_random_dog_sound()
                reply = f"{sfx} Microphones reactivated. I am listening again." if is_en else f"{sfx} Microfono riattivato. Sono di nuovo in ascolto."
                await self.stream_manager.broadcast_ui({
                    "type": "TRANSCRIPT",
                    "user_text": f"[{cmd_name} from console]" if is_en else f"[{cmd_name} da console]",
                    "axl_text": reply,
                })
                print(f"[Console] {reply}")

            # 6. TELEMETRY HUD
            elif cmd_name in ["/telem", "/telemetry", "/telemetria"]:
                target = args_str.lower().strip() or "slave"
                if target in ["off", "chiudi", "hide", "close"]:
                    await self.stream_manager.set_telemetry_mode(False)
                    print("[Console] Telemetry HUD closed on Visor.")
                elif target in ["server", "master", "slave", "pc", "kiosk", "android"]:
                    norm_target = "server" if target in ["server", "master"] else ("kiosk" if target in ["kiosk", "android"] else "slave")
                    await self.stream_manager.set_telemetry_mode(True, target=norm_target)
                    print(f"[Console] Telemetry HUD opened for: {norm_target.upper()}")
                else:
                    print("[Console] Usage: /telem <server | slave | kiosk | off>")

            # 7. TASKS
            elif cmd_name in ["/tasks", "/task", "/compiti", "/promemoria", "/todo"]:
                await self._handle_tasks_command(args_str)

            # 8. CALENDAR
            elif cmd_name in ["/calendar", "/cal", "/calendario"]:
                await self._handle_calendar_command(args_str)

            # 9. SPOTIFY & WI-FI SPEAKERS
            elif cmd_name in ["/spotify", "/music", "/musica"]:
                await self._handle_spotify_command(args_str)

            # 10. AUDIO LINK
            elif cmd_name == "/audio":
                subcmd = args_str.lower().strip()
                if subcmd in ["status", "info", "stato"]:
                    ac = self.stream_manager.active_client
                    if ac and ac.client:
                        print(f"[Console] Active audio client: {ac.client.host}:{ac.client.port}")
                    else:
                        print("[Console] No audio source currently connected to /ws/audio.")
                elif subcmd in ["kick", "disconnect", "stacca"]:
                    ac = self.stream_manager.active_client
                    if ac:
                        await ac.close(code=1000, reason="Kicked by server admin")
                        self.stream_manager.active_client = None
                        print("[Console] Active audio client disconnected successfully.")
                    else:
                        print("[Console] No active audio client to disconnect.")
                else:
                    print("[Console] Usage: /audio <status | kick>")

            # 10. STOP SPEECH
            elif cmd_name in ["/stop", "/halt", "/zitto", "/taci"]:
                self.stream_manager.stop_speech()
                print("[Console] Vocal speech aborted immediately.")

            # 11. STATUS & PID
            elif cmd_name in ["/status", "/info", "/stato"]:
                self._print_status()

            elif cmd_name == "/pid":
                self._print_pid()

            # 12. CLEAR SCREEN
            elif cmd_name in ["/clear", "/cls"]:
                os.system("clear" if os.name != "nt" else "cls")

            # 13. BRAIN MEMORY MANAGEMENT
            elif cmd_name in ["/clear_memory", "/reset_memory", "/forget", "/dimentica", "/pulisci_memoria"]:
                brain = self.stream_manager.brain
                if not brain:
                    print("[Console] Error: Brain is not initialized.")
                else:
                    prev_count = len(brain.text_history)
                    brain.reset_session()
                    print(f"[Console] Brain conversational memory cleared ({prev_count} message(s) removed; session reset).")

            elif cmd_name in ["/memory", "/memoria"]:
                brain = self.stream_manager.brain
                if not brain:
                    print("[Console] Error: Brain is not initialized.")
                else:
                    sub = args_str.lower().strip()
                    if sub in ["clear", "reset", "pulisci", "dimentica"]:
                        prev_count = len(brain.text_history)
                        brain.reset_session()
                        print(f"[Console] Brain conversational memory cleared ({prev_count} message(s) removed; session reset).")
                    elif sub in ["", "status", "info", "stato"]:
                        msg_count = len(brain.text_history)
                        turns = msg_count // 2
                        prov = brain.active_provider.upper()
                        print(f"[Console] Brain memory ({prov}): {turns}/{brain.max_history_turns} turns ({msg_count} messages) in text_history.")
                    else:
                        print("[Console] Usage: /memory [status | clear]")

            # 14. BRAIN / MODEL ROUTING & QUOTA
            elif cmd_name in ["/brain", "/model"]:
                brain = self.stream_manager.brain
                if not brain:
                    print("[Console] Error: Brain is not initialized.")
                elif not args_str.strip():
                    self._print_brain_status()
                else:
                    await self._handle_brain_command(brain, args_str.strip())

            elif cmd_name == "/quota":
                self._print_quota()

            # 15. LOG LEVEL
            elif cmd_name in ["/loglevel", "/log"]:
                lvl_arg = args_str.strip().lower()
                level_map = {
                    "debug": logging.DEBUG,
                    "info": logging.INFO,
                    "warning": logging.WARNING,
                    "warn": logging.WARNING,
                    "error": logging.ERROR,
                    "critical": logging.CRITICAL,
                }
                if not lvl_arg:
                    cur_lvl = logging.getLevelName(logging.getLogger().level)
                    print(f"[Console] Current log level: {cur_lvl}")
                elif lvl_arg in level_map:
                    logging.getLogger().setLevel(level_map[lvl_arg])
                    print(f"[Console] Log level updated to: {logging.getLevelName(level_map[lvl_arg])}")
                else:
                    print("[Console] Usage: /loglevel <debug | info | warning | error>")

            # 16. CONNECTED CLIENTS & SLAVE STATUS
            elif cmd_name == "/clients":
                await self._print_clients()

            # 17. UPTIME & PROCESS RESOURCES
            elif cmd_name == "/uptime":
                self._print_uptime()

            else:
                print(f"[Console] Unknown command '{cmd_name}'. Type /help for available commands.")
        except Exception as exc:
            print(f"[Console Error]: {exc}")

    async def _handle_speak_command(self, args_str: str):
        if not args_str:
            print("[Console] Usage: /speak [--en|--it] <text to speak>")
            return

        lang_override = None
        text_to_speak = args_str

        # Check for optional language override flag
        if text_to_speak.startswith("--en ") or text_to_speak.startswith("-en "):
            lang_override = "en"
            text_to_speak = text_to_speak.split(maxsplit=1)[1]
        elif text_to_speak.startswith("--it ") or text_to_speak.startswith("-it "):
            lang_override = "it"
            text_to_speak = text_to_speak.split(maxsplit=1)[1]

        detected = lang_override or self.stream_manager.tts._detect_language(text_to_speak)
        lang_label = "Italian (Diego / Giovanni fallback)" if detected == "it" else "English (Piper Bryce)"
        print(f"[Console] Vocalizing [{lang_label}]: \"{text_to_speak}\"...")

        await self.stream_manager.broadcast_ui({
            "type": "TRANSCRIPT",
            "user_text": "[Admin Console]",
            "axl_text": text_to_speak,
        })
        success = await self.stream_manager.speak_text(text_to_speak, lang=detected)
        if not success:
            print("[Console] Notice: No audio client connected or synthesis failed.")

    async def _handle_stranger_test_command(self, args_str: str):
        """
        Simulates an unauthorized stranger turn to test biometric distrust, security breach alert HUD,
        and canine hostility response.
        Temporarily assumes RESTRICT or PARANOID mode without modifying global server settings.
        """
        # Determine effective test security mode (temporary for this turn)
        current_mode = self.stream_manager.verifier.security_mode if self.stream_manager.verifier else "friendly"
        test_mode = current_mode if current_mode in ["restrict", "paranoid"] else "restrict"

        raw_query = args_str.strip()
        # Support optional mode flags: e.g. /stranger_test --paranoid metti in muto
        if raw_query.startswith("--paranoid ") or raw_query == "--paranoid":
            test_mode = "paranoid"
            raw_query = raw_query[10:].strip()
        elif raw_query.startswith("--restrict ") or raw_query == "--restrict":
            test_mode = "restrict"
            raw_query = raw_query[10:].strip()
        elif raw_query.startswith("-p ") or raw_query == "-p":
            test_mode = "paranoid"
            raw_query = raw_query[2:].strip()
        elif raw_query.startswith("-r ") or raw_query == "-r":
            test_mode = "restrict"
            raw_query = raw_query[2:].strip()

        # Default query if empty
        query = raw_query if raw_query else "Chi sei?"

        print(f"\n[Console -> Stranger Simulation ({test_mode.upper()} mode)]: \"{query}\"")
        print(" [!] Simulating biometric unauthorized access: STRANGER_TERMINAL (score: 0.200)")

        # 1. Broadcast biometric failure event to Visor HUD
        await self.stream_manager.broadcast_ui({
            "type": "AUTH_EVENT",
            "identity": "STRANGER_TERMINAL",
            "score": 0.20,
            "authorized": False,
            "alert": True,
        })

        # 2. Trigger perimeter security breach strobe alert on Visor HUD
        await self.stream_manager.broadcast_ui({
            "type": "STATE_CHANGE",
            "state": "ALERT",
            "label": "SECURITY BREACH",
            "sub": "UNAUTHORIZED SPEAKER ACCESS",
        })

        # 3. Process query through cognitive pipeline with unauthorized credentials
        cmd_lang = detect_language(query)
        reply = await self.stream_manager.process_text_command(
            transcript=query,
            identity="STRANGER_TERMINAL",
            is_authorized=False,
            sec_mode=test_mode,
            sim_score=0.20,
            lang=cmd_lang,
        )
        print(f"[A-X-L Stranger Response]: {reply}\n")

    async def _handle_tasks_command(self, args_str: str):
        subparts = args_str.split(maxsplit=1)
        sub = subparts[0].lower() if subparts else "list"
        arg = subparts[1].strip() if len(subparts) > 1 else ""

        if sub in ["add", "new", "aggiungi", "crea"]:
            if not arg:
                print("[Console] Usage: /tasks add <task description>")
                return
            t = task_manager.add_task(arg)
            print(f"[Console] Task #{t['id']} added: \"{t['text']}\"")
        elif sub in ["list", "ls", "show", "lista", "elenco"]:
            all_flag = "--all" in arg or "-a" in arg
            tasks = task_manager.list_tasks(include_completed=False, today_only=not all_flag)
            scope_label = "ALL ACTIVE" if all_flag else "TODAY"
            if not tasks:
                if all_flag:
                    print("[Console] No pending tasks found.")
                else:
                    print("[Console] No tasks found for today. (Use '/tasks list --all' to view all tasks)")
                return
            print(f"\n--- A-X-L TASKS [{scope_label}] ---")
            for t in tasks:
                status = "[X]" if t.get("completed") else "[ ]"
                print(f" {status} #{t['id']}: {t['text']} (created: {t['created_at']})")
            print("--------------------\n")
        elif sub in ["done", "complete", "fatto", "completa"]:
            try:
                tid = int(arg)
                if task_manager.complete_task(tid):
                    print(f"[Console] Task #{tid} marked as completed.")
                else:
                    print(f"[Console] Task #{tid} not found.")
            except ValueError:
                print("[Console] Usage: /tasks done <task_id>")
        elif sub in ["remove", "rm", "delete", "elimina", "rimuovi"]:
            try:
                tid = int(arg)
                if task_manager.remove_task(tid):
                    print(f"[Console] Task #{tid} deleted.")
                else:
                    print(f"[Console] Task #{tid} not found.")
            except ValueError:
                print("[Console] Usage: /tasks remove <task_id>")
        elif sub in ["clear", "pulisci"]:
            count = task_manager.clear_completed()
            print(f"[Console] Cleared {count} completed tasks.")
        else:
            print("[Console] Usage: /tasks <add <text> | list [--all] | done <id> | remove <id> | clear>")

    async def _handle_calendar_command(self, args_str: str):
        subparts = args_str.split(maxsplit=1)
        sub = subparts[0].lower() if subparts else "list"
        arg = subparts[1].strip() if len(subparts) > 1 else ""

        if sub in ["add", "new", "aggiungi", "crea"]:
            if not arg:
                print("[Console] Usage: /calendar add <title> [date/time (e.g. 2026-11-12 15:30 or 18:00)]")
                return
            title = arg
            dt_str = ""
            words = arg.rsplit(maxsplit=2)
            if len(words) >= 3 and (":" in words[-1] or "-" in words[-2]):
                title = words[0]
                dt_str = f"{words[1]} {words[2]}"
            elif len(words) >= 2 and ":" in words[-1]:
                title = arg.rsplit(maxsplit=1)[0]
                dt_str = words[-1]

            ev = task_manager.add_calendar_event(title, date_time_str=dt_str)
            print(f"[Console] Event #{ev['id']} scheduled: \"{ev['title']}\" at {ev['date_time']}")

            # Dispatch Intent to connected Android Kiosk over WebSocket (CalendarContract)
            await self.stream_manager.broadcast_ui({
                "type": "INTENT",
                "action": "add_calendar_event",
                "title": ev["title"],
                "description": ev.get("description", ""),
                "begin_time": ev["begin_time_ms"],
                "end_time": ev["end_time_ms"],
            })
            print("[Console] Intent dispatched via WebSocket to Android Kiosk (CalendarContract).")

        elif sub in ["list", "ls", "show", "lista", "elenco"]:
            all_flag = "--all" in arg or "-a" in arg
            events = task_manager.list_calendar_events(today_only=not all_flag)
            scope_label = "ALL SCHEDULED" if all_flag else "TODAY"
            if not events:
                if all_flag:
                    print("[Console] No events scheduled in calendar.")
                else:
                    print("[Console] No events scheduled for today. (Use '/calendar list --all' to view all events)")
                return
            print(f"\n--- A-X-L CALENDAR [{scope_label}] ---")
            for e in events:
                print(f" #{e['id']}: {e['title']} - {e['date_time']}")
            print("-----------------------\n")
        elif sub in ["remove", "rm", "delete", "elimina", "rimuovi"]:
            try:
                eid = int(arg)
                if task_manager.remove_calendar_event(eid):
                    print(f"[Console] Event #{eid} deleted.")
                else:
                    print(f"[Console] Event #{eid} not found.")
            except ValueError:
                print("[Console] Usage: /calendar remove <event_id>")
        else:
            print("[Console] Usage: /calendar <add <title> [datetime] | list [--all] | remove <id>>")

    async def _handle_spotify_command(self, args_str: str):
        """Admin command handler for inspecting and controlling Spotify Connect and Sonos speakers."""
        subparts = args_str.split(maxsplit=1)
        sub = subparts[0].lower() if subparts else "status"
        arg = subparts[1].strip() if len(subparts) > 1 else ""

        if sub in ["status", "stato"]:
            cfg = spotify_controller.is_configured()
            auth = spotify_controller.is_authenticated()
            print(f"[Spotify] Configured (.env): {cfg} | Authenticated: {auth} | Redirect URI: {spotify_controller.redirect_uri}")
            if cfg and not auth:
                print("[Spotify] Open http://127.0.0.1:8000/spotify/login on the Master PC to authorize.")
            if auth:
                print(f"[Spotify] {await asyncio.to_thread(get_now_playing)}")
        elif sub in ["devices", "speakers", "ls", "list", "dispositivi"]:
            res = await asyncio.to_thread(list_music_devices)
            print(f"[Spotify Devices] {res}")
        elif sub in ["pair", "accoppia", "zeroconf"]:
            res = await asyncio.to_thread(spotify_controller.pair_zeroconf, 60)
            print(f"[Spotify Pair] {res.get('message')}")
        elif sub in ["sonos-accounts", "accounts", "sn"]:
            info = await asyncio.to_thread(spotify_controller.inspect_sonos_spotify_accounts)
            if not info.get("ok"):
                print(f"[Sonos] {info.get('message')}")
                return
            print(f"[Sonos] Room: {info['room']} ({info['ip']}) | Active queue: sid={info['active_queue_sid']} sn={info['active_queue_sn']} token={info['active_queue_token']}")
            print(f"[Sonos] Pinned in .env (SONOS_SPOTIFY_SN): {info['env_forced_sn'] or 'auto (not pinned)'}")
            accs = info.get("accounts") or []
            if accs:
                for a in accs:
                    print(f"  - sn={a.get('sn')} | type={a.get('type')} | user='{a.get('username')}' | nick='{a.get('nickname')}'")
            else:
                print("  (Sonos firmware did not expose /status/accounts XML; use '/spotify sonos-test <1|2>' to test which sn belongs to your account)")
        elif sub == "sonos-test":
            sn_val = arg.split()[0].strip() if arg else ""
            if not sn_val.isdigit():
                print("[Console] Usage: /spotify sonos-test <sn_number> (e.g. /spotify sonos-test 1 or 2)")
                return
            sonos_list = await asyncio.to_thread(spotify_controller.discover_sonos_speakers, 1.5, True)
            coords = [s for s in sonos_list if s.get("is_coordinator", True)] or sonos_list
            if not coords:
                print("[Sonos] No Sonos speaker found on Wi-Fi LAN.")
                return
            item = await asyncio.to_thread(spotify_controller.search_spotify, "Waterloo ABBA", "track")
            if not item:
                print("[Sonos] Could not search Spotify track for test.")
                return
            ok = await asyncio.to_thread(spotify_controller.play_spotify_item_on_sonos_upnp, coords[0], item, 8, sn_val)
            print(f"[Sonos Test sn={sn_val}] ok={ok} -> Check your Spotify app to see which account started playing!")
        elif sub in ["now", "current", "playing"]:
            res = await asyncio.to_thread(get_now_playing)
            print(f"[Spotify Now] {res}")
        elif sub in ["play", "riproduci"]:
            if not arg:
                res = await asyncio.to_thread(media_control, "play")
                print(f"[Spotify] {res}")
                return
            target = ""
            query = arg
            if " --on " in arg:
                query, target = arg.split(" --on ", 1)
            res = await asyncio.to_thread(play_music, query.strip(), target.strip())
            print(f"[Spotify] {res}")
        elif sub in ["transfer", "move", "sposta"]:
            if not arg:
                print("[Console] Usage: /spotify transfer <speaker_name>")
                return
            res = await asyncio.to_thread(play_music, "", arg)
            print(f"[Spotify] {res}")
        elif sub in ["pause", "stop", "pausa", "next", "prev", "previous", "resume", "restart", "rewind"]:
            action_name = "previous" if sub == "prev" else ("pause" if sub == "pausa" else sub)
            res = await asyncio.to_thread(media_control, action_name, arg)
            print(f"[Spotify] {res}")
        elif sub in ["loop", "repeat", "ripeti"]:
            lparts = arg.split(maxsplit=1) if arg else []
            first = lparts[0].lower().strip() if lparts else ""
            if first in ["track", "song", "canzone", "brano", "context", "playlist", "album", "off", "toggle", "cycle"]:
                rep_mode = first
                tgt = lparts[1].strip() if len(lparts) > 1 else ""
            else:
                rep_mode = "toggle"
                tgt = arg
            res = await asyncio.to_thread(media_control, "loop", tgt, None, rep_mode)
            print(f"[Spotify] {res}")
        elif sub in ["vol", "volume"]:
            vol_arg = arg
            tgt = ""
            if " --on " in vol_arg:
                vol_arg, tgt = [x.strip() for x in vol_arg.split(" --on ", 1)]
            vparts = vol_arg.split(maxsplit=1)
            if not vparts:
                print("[Console] Usage: /spotify vol <0-100|up|down|mute> [--on <speaker>]")
                return
            first_v = vparts[0].lower()
            if not tgt and len(vparts) > 1:
                tgt = vparts[1].strip()
            if first_v in ("up", "+"):
                res = await asyncio.to_thread(media_control, "volume_up", tgt, None)
            elif first_v in ("down", "-"):
                res = await asyncio.to_thread(media_control, "volume_down", tgt, None)
            elif first_v == "mute":
                res = await asyncio.to_thread(media_control, "mute", tgt, None)
            else:
                try:
                    vol = int(first_v)
                except ValueError:
                    print("[Console] Volume must be an integer (0-100) or up/down/mute.")
                    return
                res = await asyncio.to_thread(media_control, "set_volume", tgt, vol)
            print(f"[Spotify] {res}")
        else:
            print("[Console] Usage: /spotify <status | devices | pair | sonos-accounts | sonos-test <1|2> | now | play <query> [--on <speaker>] | transfer <speaker> | pause | resume | next | prev | restart | loop [track|context|off|toggle] [speaker] | vol <0-100|up|down|mute> [--on <speaker>]>")

    def _print_status(self):
        sec_mode = self.stream_manager.verifier.security_mode if self.stream_manager.verifier else "unknown"
        profiles = list(self.stream_manager.verifier.enrolled_profiles.keys()) if self.stream_manager.verifier else []
        ac = self.stream_manager.active_client
        ac_str = f"{ac.client.host}:{ac.client.port}" if (ac and ac.client) else "None (Offline)"
        ui_count = len(self.stream_manager.ui_clients)
        node_tags = [info.get("node_tag", "UNKNOWN") for info in self.stream_manager.ui_client_info.values()]

        print("\n" + "=" * 55)
        print(" A-X-L CORE STATUS (Admin Inspection)")
        print("=" * 55)
        print(f" * Process PID:       {os.getpid()} ({platform.system()})")
        print(f" * Security Mode:     {sec_mode.upper()}")
        print(f" * Microphone State:  {'MUTED' if self.stream_manager.is_muted else 'ACTIVE (Listening)'}")
        print(f" * Telemetry HUD:     {'ON (' + self.stream_manager.telemetry_target.upper() + ')' if self.stream_manager.telemetry_active else 'OFF'}")
        print(f" * Active Audio Link: {ac_str}")
        print(f" * Connected Visors:  {ui_count} screen(s) -> {', '.join(node_tags) if node_tags else 'None'}")
        print(f" * Voice Profiles:    {', '.join(profiles) if profiles else 'None'}")
        print("=" * 55 + "\n")

    def _print_pid(self):
        pid = os.getpid()
        sys_name = platform.system()
        kill_hint = f"taskkill /PID {pid} /F" if os.name == "nt" else f"kill {pid}"
        print(
            f"[Console] Process PID: {pid} | OS: {sys_name} {platform.release()} "
            f"| Python {platform.python_version()} | Terminate cmd: `{kill_hint}`"
        )

    async def _handle_brain_command(self, brain: Any, args_str: str):
        parts = args_str.split(maxsplit=1)
        sub = parts[0].lower().strip()
        rest = parts[1].strip() if len(parts) > 1 else ""

        if sub == "provider":
            if not rest:
                st = brain.get_brain_status()
                print(f"[Console] Active provider: {st['provider'].upper()} | Available: {', '.join(st['registered_providers'])}")
                print("[Console] Usage: /brain provider <gemini | openai | claude | local>")
                return
            try:
                desc = brain.set_provider(rest, persist=True)
                print(f"[Console] Brain provider switched -> {desc} (saved to data/brain_config.json)")
            except ValueError as exc:
                print(f"[Console] Error: {exc}")
        elif sub == "offline":
            low = rest.lower()
            if low in ("on", "true", "1", "yes", "si", "sì"):
                desc = brain.set_offline_only(True, persist=True)
                set_offline_only_mode(True)
                print(f"[Console] Offline-only mode -> {desc}")
            elif low in ("off", "false", "0", "no"):
                desc = brain.set_offline_only(False, persist=True)
                set_offline_only_mode(False)
                print(f"[Console] Offline-only mode -> {desc}")
            else:
                print("[Console] Usage: /brain offline <on | off>")
        elif sub == "local-url":
            if not rest:
                st = brain.get_brain_status()
                print(f"[Console] Current local LLM base URL: {st.get('local_base_url', '')}")
                print("[Console] Usage: /brain local-url <http://127.0.0.1:11434/v1>")
                return
            try:
                url = brain.set_local_url(rest, persist=True)
                print(f"[Console] Local LLM base URL updated -> {url}")
            except ValueError as exc:
                print(f"[Console] Error: {exc}")
        elif sub == "fallback":
            fb_parts = rest.split(maxsplit=1) if rest else []
            fb_cmd = fb_parts[0].lower().strip() if fb_parts else ""
            if fb_cmd in ("on", "true", "1", "yes", "si", "sì"):
                desc = brain.set_cross_provider_fallback(True, persist=True)
                print(f"[Console] Cross-provider fallback -> {desc}")
            elif fb_cmd in ("off", "false", "0", "no"):
                desc = brain.set_cross_provider_fallback(False, persist=True)
                print(f"[Console] Cross-provider fallback -> {desc}")
            elif fb_cmd == "order" and len(fb_parts) > 1:
                order = [x.strip().lower() for x in fb_parts[1].replace(",", " ").split() if x.strip()]
                desc = brain.set_cross_provider_fallback(True, order=order, persist=True)
                print(f"[Console] Cross-provider fallback -> {desc}")
            else:
                print("[Console] Usage: /brain fallback <on | off | order p1,p2,...>")
        elif sub == "local-models":
            st = brain.get_brain_status()
            url = st.get("local_base_url", "")
            models = await brain.list_local_models()
            if not models:
                print(f"[Console] No local models found at {url} (is Ollama / LM Studio / llama.cpp running?)")
            else:
                print(f"[Console] Local models available at {url}:")
                for m in models:
                    print(f"   - {m}")
                print("[Console] Select one with: /brain <model_id> (or switch provider with: /brain provider local)")
        else:
            desc = brain.set_mode(args_str, persist=True)
            print(f"[Console] Brain mode updated -> {desc}")

    def _print_brain_status(self):
        brain = self.stream_manager.brain
        if not brain:
            print("[Console] Error: Brain is not initialized.")
            return
        st = brain.get_brain_status()
        providers = ", ".join(st["registered_providers"])
        configured = ", ".join(st.get("configured_providers") or []) or "none"
        print("\n" + "=" * 62)
        print(" A-X-L COGNITIVE BRAIN STATUS")
        print("=" * 62)
        print(f" * Active Provider:   {st['provider'].upper()} (available: {providers})")
        print(f" * Configured:        {configured}")
        print(f" * Routing Mode:      {st['mode']}")
        print(f" * Active Model:      {st['active_model']}")
        print(f" * Fast Default:      {st['default_fast']} (thinking: {st['fast_thinking']})")
        print(f" * Smart Default:     {st['default_pro']} (thinking: {st['smart_thinking']})")
        print(f" * Offline-Only Mode: {'ON (online tools disabled)' if st.get('offline_only') else 'OFF'}")
        fb_on = st.get("cross_provider_fallback", False)
        fb_ord = ", ".join(st.get("fallback_order") or []) or "auto (configured providers)"
        print(f" * Multi-AI Fallback: {'ON (' + fb_ord + ')' if fb_on else 'OFF (single-provider)'}")
        if st["provider"] == "local" or st.get("local_base_url"):
            print(f" * Local Base URL:    {st.get('local_base_url')}")
        if st["cooldowns"]:
            cd_str = ", ".join(f"{m} ({sec}s)" for m, sec in st["cooldowns"].items())
            print(f" * Active Cooldowns:  {cd_str}")
        else:
            print(" * Active Cooldowns:  None")
        print(" * Switch commands:   /brain <auto | smart | fast | model_id>")
        print("                      /brain provider <gemini | openai | claude | local>")
        print("                      /brain fallback <on|off|order p1,p2> | offline <on|off>")
        print("                      /brain local-models | local-url <url>")
        print("=" * 62 + "\n")

    def _print_quota(self):
        brain = self.stream_manager.brain
        if not brain:
            print("[Console] Error: Brain is not initialized.")
            return
        rep = brain.get_quota_report()
        print("\n" + "=" * 72)
        print(f" A-X-L API QUOTA MONITOR (Provider: {rep['provider'].upper()} | Date: {rep['date']})")
        print(" Note: Tracked locally since process start (resets at midnight).")
        print("=" * 72)
        for row in rep["models"]:
            rpm_str = f"{row['rpm_used']}/{row['rpm_limit']}" if row["rpm_limit"] else f"{row['rpm_used']}"
            rpd_str = f"{row['rpd_used']}/{row['rpd_limit']}" if row["rpd_limit"] else f"{row['rpd_used']}"
            tok_str = f"in={row['input_tokens']} out={row['output_tokens']}"
            cd_str = f" [COOLDOWN {row['cooldown_sec']}s]" if row["cooldown_sec"] > 0 else ""
            rl_str = f" | 429s={row['rate_limit_hits']}" if row["rate_limit_hits"] > 0 else ""
            print(f" * {row['model']:<24} RPM: {rpm_str:<7} RPD: {rpd_str:<9} {tok_str}{rl_str}{cd_str}")
        print("=" * 72 + "\n")

    async def _print_clients(self):
        ac = self.stream_manager.active_client
        ac_str = f"{ac.client.host}:{ac.client.port}" if (ac and ac.client) else "Offline"

        slave_url = os.environ.get("AXL_SLAVE_URL", "http://127.0.0.1:8001")
        slave_status = f"Offline ({slave_url})"
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get(f"{slave_url}/health")
                if resp.status_code == 200:
                    slave_status = f"Online ({slave_url})"
                else:
                    slave_status = f"HTTP {resp.status_code} ({slave_url})"
        except Exception:
            pass

        print("\n" + "=" * 62)
        print(" A-X-L CONNECTED CLIENTS & NODES")
        print("=" * 62)
        print(f" * Audio Stream (/ws/audio): {ac_str}")
        print(f" * Slave PC Node:            {slave_status}")
        ui_info = self.stream_manager.ui_client_info
        print(f" * WebSocket UI Clients:     {len(ui_info)}")
        for ws, info in ui_info.items():
            tag = info.get("node_tag", "UNKNOWN")
            role = info.get("device_label") or (
                "Kiosk Service"
                if info.get("is_kiosk_service")
                else ("Android Kiosk" if info.get("is_kiosk") else "Browser")
            )
            peer = f"{ws.client.host}:{ws.client.port}" if getattr(ws, "client", None) else "unknown"
            print(f"   - [{tag}] {role:<24} @ {peer}")
        print("=" * 62 + "\n")

    def _print_uptime(self):
        started_mono = getattr(self.stream_manager, "started_at_mono", None)
        started_wall = getattr(self.stream_manager, "started_at_wall", None)
        if started_mono is not None:
            elapsed = int(max(0, time.monotonic() - started_mono))
            hours, rem = divmod(elapsed, 3600)
            mins, secs = divmod(rem, 60)
            up_str = f"{hours}h {mins}m {secs}s"
        else:
            up_str = "unknown"
        start_dt = (
            datetime.datetime.fromtimestamp(started_wall).strftime("%Y-%m-%d %H:%M:%S")
            if started_wall is not None
            else "unknown"
        )
        proc = psutil.Process(os.getpid())
        rss_mb = proc.memory_info().rss / (1024 * 1024)
        cpu_pct = proc.cpu_percent(interval=0.05)
        print(
            f"[Console] Uptime: {up_str} (started {start_dt}) | PID: {os.getpid()} "
            f"| RAM (RSS): {rss_mb:.1f} MB | CPU: {cpu_pct:.1f}% | Python {platform.python_version()}"
        )

    def _print_help(self):
        print("\n--- ADMIN CONSOLE COMMANDS (Minecraft-style) ---")
        print(" /speak <text>            : Synthesizes TTS and plays on audio client (/say, /answer, /parla)")
        print("                            (Auto-detects Italian [Diego/Giovanni] or English [Piper Bryce]; use --en or --it)")
        print(" /ask <query>             : Queries Gemini Brain as Admin and speaks the answer (/q, /chiedi)")
        print(" /stranger_test [query]   : Simulates unauthorized stranger input in RESTRICT/PARANOID mode (/stranger)")
        print(" /tasks [add|list|done|rm]: Manages to-do task list (/tasks add buy milk, /tasks done 1)")
        print(" /calendar [add|list|rm]  : Manages events & dispatches Intent to Android/Google Calendar")
        print(" /mode <mode>             : Sets security mode (friendly | restrict | paranoid)")
        print(" /mute / /unmute          : Disables or re-enables microphone audio listening (/muto)")
        print(" /telem <target|off>      : Toggles telemetry HUD on Visor (server | slave | kiosk | off)")
        print(" /spotify <subcmd>        : Spotify Connect & Sonos control (status | devices | play <q> [--on <spk>] | pause | next | prev | loop [track|context|off] | vol <0-100>)")
        print(" /audio <status|kick>     : Inspects or disconnects the active audio stream client")
        print(" /status                  : Shows system health, connected screens, and biometric profiles")
        print(" /pid                     : Shows Master Server PID, OS info, and external terminate command")
        print(" /brain [subcmd]          : Status, routing (auto|smart|fast|<model_id>), provider <gemini|openai|claude|local>, local-models, offline <on|off>")
        print(" /quota                   : Shows locally tracked RPM/RPD/tokens & active 429 cooldowns")
        print(" /loglevel [level]        : Shows or sets runtime log verbosity (debug | info | warning | error)")
        print(" /clients                 : Lists connected audio, UI WebSocket clients (with IP), and Slave PC status")
        print(" /uptime                  : Shows server uptime, start time, PID, and process RAM/CPU usage")
        print(" /stop                    : Stops A-X-L vocal speech immediately (/halt, /zitto)")
        print(" /clear_memory            : Clears Gemini conversational memory & resets session (/forget, /memory clear)")
        print(" /clear                   : Clears the terminal screen")
        print(" /help                    : Displays this command manual")
        print("------------------------------------------------\n")
