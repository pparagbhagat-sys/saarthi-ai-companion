# SAARTHI for Radxa Cubie A7A

This package is the Radxa-specific build. It is kept separate from the laptop project. It targets the official 64-bit Debian Linux image and does not flash or replace the board OS.

## Features and where they run

- The Python web server, browser UI, local face detection, and facial-expression estimate run on the A7A CPU. The A7A NPU is not used in this package.
- Gemini Live handles the conversation remotely over the internet. The app streams microphone audio and, when enabled, camera frames to Gemini. Keep a valid `GEMINI_API_KEY` in the private `.env` file.
- SAARTHI receives an explicit creator identity in both its system prompt and fallback prompt: “I am Saarthi created to be a human like companion designed by Parag Bhagat.”
- Local CV displays tentative facial-expression scores. Gemini Live receives the same enabled video frames plus microphone audio and is prompted to consider words, voice qualities, and visible expression together. These are uncertain cues, not a reliable emotion diagnosis.
- The UI includes USB camera, microphone, and speaker selectors. Grant browser permissions first; device names may not appear until permission is granted. The browser must run on the A7A to use USB devices physically attached to the A7A.
- Optional wake and pause phrases default to **Saarthi** and **Saarthi pause**. Turn them on from **USB devices, voice commands and speaker**. They use the browser's SpeechRecognition implementation when available; browser support and speech-service availability vary, and recognition may need internet access. If it is unavailable, start and stop with the on-screen buttons.
- Yes/no head nods and shakes are treated as tentative cues after a yes/no question. This is not sign-language recognition.

## Speaker and GPIO wiring

The app sends speech to the selected browser audio output. Choose the A7A analog audio output, a USB audio device, or an audio output exposed by the OS. The A7A has an analog audio jack. A GPIO pin cannot drive a speaker directly. For a GPIO-header-connected speaker, use an I²S DAC and an amplifier, connect them to the appropriate A7A I²S pins, and configure the Linux sound device as the system/browser output. A passive speaker must not be wired directly to GPIO. See Radxa's [Cubie A7A hardware documentation](https://docs.radxa.com/en/cubie/a7a), [GPIO pinout](https://docs.radxa.com/en/cubie/a7a/hardware-use/pin-gpio), and [audio usage guide](https://docs.radxa.com/en/cubie/a7a/system-config/audio-usage).

You can inspect Linux audio devices with `arecord -l` and `aplay -l`. An I²S DAC will appear in the browser's speaker list only after its driver and OS sound configuration are working.

## Install on the board

Copy and unzip this package onto the A7A, then in a terminal (or SSH session) run:

```sh
chmod +x start_saarthi_radxa.sh
./start_saarthi_radxa.sh --setup
```

The setup creates `.venv`, installs the Python requirements, and copies `.env.example` to `.env` if `.env` does not exist. Add your Gemini API key to `.env` on the A7A, then start the server:

```sh
./start_saarthi_radxa.sh
```

Open `http://127.0.0.1:8790` in a browser running on the A7A, allow microphone and camera access, select the connected devices, and press the microphone button. To use wake/pause phrases, expand the hardware controls and enable the wake word.

The first camera session may download the YuNet face model and EmotiEffLib model. Keep internet access enabled for that first run. CPU inference may be slower than on a desktop.

## Starting over SSH

The server listens on `127.0.0.1:8790` and can be launched in an SSH shell:

```sh
ssh <user>@<radxa-ip>
cd <project-directory>
./start_saarthi_radxa.sh
```

Keep that SSH session open while the server runs. To open the web UI from another computer, create a tunnel there:

```sh
ssh -L 8790:127.0.0.1:8790 <user>@<radxa-ip>
```

Then open `http://127.0.0.1:8790` on that computer. In this arrangement, the browser will use the other computer's camera and microphone, because browser media devices belong to the computer running the browser. To use the A7A's USB camera and microphone, run the browser on the A7A desktop. A headless SSH session alone does not forward USB devices or the A7A desktop's browser audio/video; this package does not set up USB/IP, remote desktop, or network media forwarding.

The server remains loopback-only and has no login system. Do not change it to listen on all network interfaces or expose the port publicly.

## Requirements and limits

- Radxa Cubie A7A with 64-bit Debian Linux, Python 3.9+, `python3-venv`, and `python3-pip`.
- Internet access for Gemini Live, Python setup, first-run model downloads, and (depending on browser) speech recognition.
- A Gemini API key that has Live API access.
- 4 GB RAM minimum recommended; 6 GB or more gives more headroom for desktop, browser, CV, and Python dependencies.
- This package has not been validated on Android, Buildroot, or Tina Linux.
- The app uses CPU for CV; the board's 3 TOPS NPU requires a separate Allwinner-specific integration and compatible converted models.

## Troubleshooting

- `uname -m` should report `aarch64`. Install `python3-venv` and `python3-pip` through Debian if setup cannot create `.venv`.
- If the camera or microphone is missing, check that it appears in Linux, grant browser permission, then reopen the device selector. USB devices are available to the board's browser only when attached and recognized by the A7A OS.
- If speaker selection is unavailable, choose the default output in Linux audio settings. The browser may not support per-output routing; in that case it uses the OS default.
- If wake-word recognition is unsupported or denied, use the on-screen start/stop controls. This browser feature is separate from Gemini's conversation audio.
- If the expression model cannot download, check internet access and retry after setup.
- If Gemini rejects the key/model, check `GEMINI_LIVE_MODEL` and Live API access.

## Privacy and data

Conversation history and consented memories are stored under `data/`. The mic stream and enabled camera frames are sent to Gemini Live. Enabling browser SpeechRecognition may also send speech to the browser's configured recognition service. Disable wake recognition when you do not want it listening. Guardian email alerts, if configured, remain controlled by the private `.env` settings. Do not share `.env` or expose the server to an untrusted network.
