# Antiflicker Local

Remove flicker from your videos, right on your computer.

A local web app that reduces periodic brightness and color flicker in video. Drop a clip, choose an export format, and follow the render in your browser. Use the language menu to switch between English and French.

> [!TIP]
> **Still see flicker? Run another pass.** Drop the corrected export back into Antiflicker and process it again. You can repeat this as long as each pass visibly improves the clip. Choose a lossless export for intermediate passes if you want to avoid adding compression artifacts each time.

## Getting started

### macOS

1. Click **Code → Download ZIP** in GitHub and unzip the download in a writable folder.
2. Double-click **Install-Antiflicker.command** in Finder. If the Apple Command Line Tools dialog appears, finish that installation and double-click the installer again. If macOS blocks the downloaded script, you can open Terminal, type `zsh ` (with a trailing space), drag the installer into Terminal, and press Return.
3. The installer sets up Homebrew if needed, checks Python and FFmpeg, installs the Python dependency into a local virtual environment, and opens the app in your browser.
4. For later sessions, double-click **Lancer-Antiflicker.command**.

The browser interface runs at `http://127.0.0.1:8765`. Exports are saved in `renders` by default. On macOS, click **Browse…** next to **Output folder** and select a folder. You can also paste the absolute path of an existing folder.

On Linux, install the same dependencies and a C compiler, then run:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

## How it works

The engine uses the same spatial correction validated on 25 fps footage. It analyzes downscaled frames, looks for hard cuts, and estimates the dominant flicker frequency from five-second blocks. For each block it recalculates the local amplitude and phase of the brightness and color correction. It blends the correction between adjacent blocks within a shot and applies smooth correction maps to the full-resolution frames.

**Auto · every 5 s** and **Auto · every 2 s** estimate frequency locally and recalculate correction strength and phase for each block. The engine interpolates the supported frequencies within a shot and keeps phase continuous. When a stable overall reference is detected, local measurements are restricted to a narrow band around it to avoid tracking camera or subject motion. Blocks without a clear reading inherit the nearby measurements or the overall frequency. Two-second blocks can follow faster changes, while five-second blocks provide better frequency resolution.

**Auto · stable frequency, 5 s blocks** is the default. It uses one detected frequency and recalculates correction strength and phase every five seconds. **Fixed · 5 Hz, 5 s blocks** uses a 5 Hz reference and recalculates the correction in five-second blocks. Multiple light sources, repetitive motion, and some rolling-shutter patterns may need a manually selected frequency or separate processing by shot.

## Export formats

| Mode | Encoding |
| --- | --- |
| Match source | Keeps the original container, H.264 or HEVC codec, pixel format, resolution and frame rate. The corrected video is re-encoded and targets the original bitrate. |
| MP4 · Near source file size | 10-bit H.264 targets the original video bitrate. Actual file size can vary. |
| MP4 · High-quality H.264 | Lossy 10-bit H.264 at CRF 17. |
| MOV · High-quality H.264 | The same H.264 settings in a QuickTime container. |
| MOV · ProRes 422 HQ | Lossy 10-bit editing codec. Typically produces a larger file. |
| MP4 · Lossless H.264 | Preserves the corrected video samples exactly. Produces large files and has limited playback compatibility. |

Exports preserve resolution, frame rate, frame count, color tags, and timecode. Audio tracks are copied without re-encoding. If a container cannot hold the original audio codec, choose a different export format. Proprietary camera metadata tracks are omitted.

Inputs must be progressive, constant-frame-rate, limited-range SDR video in 8-bit or 10-bit YUV 4:2:0 with even dimensions. Dragging a file into the app creates a temporary local copy in the render directory. Allow space for that copy, the analysis data, and the export. Temporary files are removed when processing finishes. Renders run one at a time. Use **Stop** to cancel the active job and remove its partial export. Reloading the page reconnects to an active job on the local server. Closing the last Antiflicker tab or window stops active jobs and shuts down the local server after a short grace period. Relaunch the app to start a new session.

## Optional Ollama summary

FFmpeg and NumPy handle the correction. If Ollama is running at `127.0.0.1:11434`, enter an installed model under **Ollama summary**. The app sends the render statistics to the local model for a short summary in the language selected when the job started. The video stays on your computer and Ollama has no effect on the correction.
