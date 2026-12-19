# SAARTHI — Smart Adaptive AI for Responsive, Thoughtful Human Interaction

![Platform](https://img.shields.io/badge/Platform-Radxa%20Cubie%20A7A-0ea5e9)
![OS](https://img.shields.io/badge/OS-Debian%2011%20(Linux%205.15)-10b981)
![Stack](https://img.shields.io/badge/Stack-Python%20AsyncIO%20%7C%20ALSA%20%7C%20OpenCV%20%7C%20ESP32-6366f1)
![Status](https://img.shields.io/badge/Status-Submitted%20%26%20Verified-success)

**SAARTHI** is a standalone, headless, multimodal desktop AI companion built on the **Radxa Cubie A7A** (Allwinner A733 octa-core SBC with 3-TOPS NPU). It combines real-time voice interaction, OpenCV facial context analysis, dual animated OLED eyes driven by an **ESP32**, and a custom gloss-white acrylic chassis with a physical **GPIO Pin 7** start/stop toggle button.

> **Research Title:** *SAARTHI: Design of a Context-Aware Conversational AI System for Multilingual Human–AI Interaction*  
> **Institution:** Department of Industrial IoT, St. Vincent Pallotti College of Engineering & Technology (SVPCET), Nagpur  
> **Team (Batch 14):** Aamod Kaley • Ansh Ukey • Rudra Dahikar • Parag Bhagat | **Guide:** Prof. Rohan Vaidya

---

## 📁 Recommended GitHub Repository Structure

Organize the files from this project into the following clean repository layout:

```text
saarthi-ai-companion/
├── README.md                              # Complete project overview, wiring & GitHub workflow (this file)
├── firmware/
│   └── esp32_eyes/                        # ESP32 UART animated OLED eye firmware (7 emotion states)
├── radxa/
│   ├── start_headless.sh                  # Launches SAARTHI with locked ALSA Mic/Speaker env vars
│   ├── headless_radxa.py                  # Full-duplex AsyncIO WebSocket, OpenCV & RMS barge-in loop
│   ├── button_control.py                  # GPIO Pin 7 physical toggle listener + startup chime
│   └── systemd/
│       └── saarthi-button.service         # Auto-start systemd unit for headless boot
├── presentation/
│   ├── saarthi_interactive_presentation.html  # Live 3D rotating showcase, voice demo & cost tiers
│   └── saarthi_presentation.html              # Static slide deck version
├── docs/
│   ├── SAARTHI_Project-1_Report.pdf       # Final-year B.Tech Project-1 report
│   └── research_paper.pdf                 # System architecture & multilingual interaction paper
└── assets/
    ├── build_before/                      # Clear acrylic chassis & internal wiring photos/videos
    ├── build_painting/                    # Masking & gloss-white acrylic spray process
    └── build_after/                       # Final assembled SAARTHI robot
```

---

## ⚙️ Hardware & Linux Device Map

| Subsystem | Hardware Component | Linux Device Node / Port | Configuration / Notes |
| :--- | :--- | :--- | :--- |
| **Core Compute** | Radxa Cubie A7A (Allwinner A733) | `wlan0` (`192.168.137.113`) | Debian 11 (`5.15.147-21-a733`), 3-TOPS NPU |
| **Speaker Out** | SPACETOUCH USB Audio + PAM8403 + 2x 40mm | `plughw:CARD=Audio,DEV=0` | `PCM` unmuted at **100%** (`0.00dB`) |
| **Microphone In** | AB13X USB Condenser Mic | `plughw:CARD=Audio_1,DEV=0` | `Mic` capture locked at **55%** (`17.59dB`) |
| **Vision** | Red-Bezel HD USB Webcam (Ring LEDs) | `/dev/video0` (V4L2) | OpenCV CLAHE + Haar cascade + 1 FPS JPEG |
| **Expressive Eyes** | ESP32 DevKit + Dual 1.3" OLEDs | `/dev/ttyUSB0` (CP210x UART) | 115200 baud, 7 synchronized emotions |
| **Power/Toggle** | Tactile Push Button | GPIO Pin 7 (40-Pin Header) | Managed by `saarthi-button.service` |

---

## 🚀 End-to-End Setup & Deployment Workflow

Run these steps on the **Radxa Cubie A7A** to reproduce the exact verified production state.

### 1. Disable Wi-Fi Power-Save (Prevent SSH & WebSocket Stalls)
```bash
sudo nmcli connection modify "$(nmcli -t -f NAME connection show --active | head -n 1)" 802-11-wireless.powersave 2
sudo iw dev wlan0 set power_save off 2>/dev/null
```

### 2. Verify Connected Peripherals
```bash
aplay -l | grep -E "Audio|Audio_1"
arecord -l | grep -E "Audio|Audio_1"
ls -l /dev/video0 /dev/ttyUSB0
```

### 3. Calibrate & Persist ALSA Audio Levels
```bash
# Unmute speaker output (CARD=Audio -> SPACETOUCH)
amixer -c Audio sset PCM 100% unmute

# Lock microphone capture gain to 55% (CARD=Audio_1 -> AB13X)
amixer -c Audio_1 sset Mic 55% unmute 2>/dev/null
amixer -c Audio_1 sset Capture 55% unmute 2>/dev/null

# Save ALSA mixer state permanently
sudo alsactl store

# Verify stereo speaker output (700 Hz test tone)
speaker-test -D "plughw:CARD=Audio,DEV=0" -c 2 -t sine -f 700 -l 1
```

### 4. Lock Explicit Audio Device Paths in SAARTHI Scripts
Ensure all three files under `/home/radxa/saarthi/` point to the verified devices:
- `SAARTHI_SPK="plughw:CARD=Audio,DEV=0"`
- `SAARTHI_MIC="plughw:CARD=Audio_1,DEV=0"`

Files updated:
- `/home/radxa/saarthi/start_headless.sh`
- `/home/radxa/saarthi/headless_radxa.py`
- `/home/radxa/saarthi/button_control.py`

### 5. Restart the Headless Pin 7 Button Service
```bash
sudo systemctl restart saarthi-button.service 2>/dev/null || \
  (pkill -f button_control.py; nohup /home/radxa/ai-env/bin/python /home/radxa/saarthi/button_control.py >/tmp/btn.log 2>&1 &)
pgrep -af button_control.py
```

---

## 🛠️ Key Engineering Fixes Documented

1. **USB Hub EMI Resets (`usb 1-1-port3: disabled by hub (EMI?)`)**
   - *Fix:* Isolated the PAM8403 5V power rail away from USB data harnesses and kept the ESP32 UART link on a clean port.
2. **ALSA Card Index Swapping (`CARD=Audio` vs `CARD=Audio_1`)**
   - *Fix:* Explicitly locked `SAARTHI_SPK` to `CARD=Audio` and `SAARTHI_MIC` to `CARD=Audio_1` across all startup and runtime scripts.
3. **Acoustic Feedback / Self-Interruption**
   - *Fix:* Tuned mic capture to **55%** and implemented a **12-frame RMS barge-in gate** (`BARGE_IN_RMS = 2600`, ~192 ms sustained speech) so speaker echo stays below the interrupt threshold.
4. **Headless Zero-Monitor Deployment**
   - *Fix:* Locked `wlan0` power-save off via `nmcli` and deployed `button_control.py` via `systemd` on physical **Pin 7**.

---

## 💰 Prototype Cost Envelope
* **Estimated Build Range:** **₹ 14,000 – ₹ 17,000** (single prototype, modular off-the-shelf hardware)
* **Interactive Presentation:** Open `presentation/saarthi_interactive_presentation.html` in any browser to explore the 3D rotating model, live OLED emotions, acoustic simulator, and subsystem cost tiers.

---

## 📤 Quick GitHub Push Commands

```bash
git init
git add .
git commit -m "Initial commit: SAARTHI hardware workflow, configs, and interactive 3D presentation"
git branch -M main
git remote add origin https://github.com/kaleyaamod-tech/saarthi-ai-companion.git
git push -u origin main
```
