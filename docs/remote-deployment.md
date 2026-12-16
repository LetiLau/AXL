# Remote & Cloud Deployment (VPN / Oracle Cloud)

By default, A-X-L is designed to run on a trusted home LAN (`192.168.x.x`) where Master (`:8000`) and Slave (`:8001`) are isolated behind your router's NAT/firewall.

If you want to access A-X-L remotely while traveling—without carrying your local Master laptop—you can host the Master Server on a Cloud VM (e.g., **Oracle Cloud Free Tier ARM / Ampere A1**) over a **private mesh VPN** instead of exposing ports to the public internet.

---

## 1. Security Model: Home LAN vs. Public Cloud

> [!WARNING]
> **Never expose ports `8000` or `8001` directly to the public internet.**
> Both `master_server/src/main.py` (`0.0.0.0:8000`) and `slave_node/slave_daemon.py` (`0.0.0.0:8001`) assume a trusted local network and do **not** enforce HTTP/WebSocket authentication or TLS out of the box.
> - On a **home Wi-Fi**, your router's NAT blocks external access unless you manually enable port forwarding or DMZ.
> - On a **public Cloud VM**, automated scanners continuously probe port `8000` within minutes. Leaving it open would allow anyone to open `/ui`, stream audio, consume your Gemini/Groq API quotas, or—if `:8001` were exposed—trigger `/execute` commands remotely.

---

## 2. Recommended Setup: Cloud VM + Private Mesh VPN (Tailscale / WireGuard)

Using **Tailscale** (built on WireGuard) lets your Cloud VM, home PC, and Android Kiosk communicate over an encrypted private tunnel (`100.x.y.z`) while keeping all A-X-L ports **completely closed** on the cloud firewall.

```mermaid
flowchart LR
    A33["Android Kiosk (4G/5G / Hotel Wi-Fi)"] <-->|"Tailscale Tunnel (100.x.y.z:8000)"| VM["Cloud Master VM (Oracle ARM)<br/>Port 8000 CLOSED publicly"]
    VM <-->|"Tailscale Tunnel (100.x.y.z:8001)"| HomePC["Home Slave PC"]
    VM <-->|"HTTPS"| CloudAPIs["Gemini / Groq / Spotify Web API"]
```

### Setup Steps
1. **Keep Cloud Firewall Closed:** On Oracle Cloud Security Lists / `iptables` / `ufw`, keep port **`8000` closed** to `0.0.0.0/0` (public web servers like Nginx on `80`/`443` can stay public independently).
2. **Install Tailscale on Each Node:**
   - **Cloud VM (Master):** Install Tailscale and sign in to your tailnet; note its Tailscale IP (e.g. `100.64.0.10`).
   - **Android Kiosk (Galaxy A33):** Install the Tailscale Android app, connect to the same tailnet, and set `100.64.0.10:8000` as the Master IP in the Visor HUD Gear Menu.
   - **Home Slave PC (Optional):** Install Tailscale on your home workstation and set `AXL_SLAVE_URL` in the Cloud VM's `master_server/.env`:
     ```env
     AXL_SLAVE_URL=http://<home-pc-tailscale-ip>:8001
     ```
3. **Use Lightweight Cloud STT:** Set `AXL_STT_BACKEND=groq` (`whisper-large-v3-turbo`) in `master_server/.env` so the VM uses **0 MB** of local Whisper RAM. With lazy-loaded offline TTS, idle Master RAM stays around **~300–500 MB**.

### Advantages Over Hotspot Travel Mode
- Works seamlessly over **4G/5G** or **hotel Wi-Fi** without needing a separate smartphone hotspot to bypass AP Isolation.
- Zero public attack surface: A-X-L is invisible to internet scanners.

---

## 3. Feature Compatibility Matrix (Cloud vs. Home LAN)

| Feature | Cloud VM + Tailscale | Notes |
|---|---|---|
| **Gemini Brain, Groq STT, Edge-TTS** | Full support | Standard outbound HTTPS; choose a nearby region (e.g., `eu-milan-1`, ~20–40 ms latency). |
| **Visor UI & Android Kiosk Audio** | Full support | Streams over the encrypted Tailscale tunnel. |
| **Spotify Connect (Web API)** | Full support | Works via Spotify Cloud Web API. *(For the one-time OAuth callback `127.0.0.1:8000/spotify/callback`, use SSH port forwarding `ssh -L 8000:127.0.0.1:8000 user@vm` or copy `data/spotify_token.json`.)* |
| **Weather, Air Quality, Web Search, Tasks, Calendar** | Full support | Calendar Intents continue reaching the Android Kiosk over `/ws/ui`. |
| **Home Workstation Slave (`:8001`)** | Full support *(with Tailscale)* | Requires Tailscale on the home PC and `AXL_SLAVE_URL=http://<tailscale-ip>:8001`. |
| **Sonos LAN Discovery (SSDP/UPnP)** | **Home LAN only** | Multicast UDP discovery (`239.255.255.250`) does not cross routed VPNs/internet; Spotify playback falls back to standard Spotify Connect Web API. |

---

## 4. Shared VM & Hardware Tips (Oracle Ampere A1)

- **ARM64 (`aarch64`) Architecture:** Oracle's Free Tier Ampere A1 instances provide generous RAM (12–24 GB) compared to x86 micro instances (1 GB). Verify that Python wheels (`onnxruntime`, `sherpa-onnx`, `piper-tts`, `pocket-tts`) install cleanly on `aarch64` inside `.venv`.
- **Co-hosting with CPU-heavy services (e.g., Minecraft servers):** If another service temporarily spikes CPU (such as chunk generation), give A-X-L slightly higher scheduling priority in its `systemd` unit so real-time VAD/audio streaming never stutters:
  ```ini
  [Service]
  Nice=-5
  ```
- **Offline TTS RAM Safety:** Even if Edge-TTS experiences a brief hiccup and loads the local fallback (`Pocket TTS` / `Piper`), A-X-L automatically unloads offline weights and runs `gc.collect()` after `AXL_OFFLINE_UNLOAD_SEC` (default `120`s).
