# Jarvis Realtime Voice Runtime Setup Guide

This guide covers the Windows setup for Jarvis Phase 3B.8 voice runtime stabilization:

- Ollama installation
- Ollama model setup
- Piper binary installation
- Piper Ryan voice download
- Required voice metadata
- Jarvis runtime configuration
- Validation commands

The goal is to get the local conversational loop working end to end:

live microphone -> STT -> LLM -> Piper -> playback

## 1. What you need first

### Required
- Windows 10 or Windows 11
- PowerShell
- Python environment already set up for `jarvis/backend`
- At least 6 to 8 GB free disk space for models and binaries
- Microphone and speakers or headphones
- Internet access for initial downloads

### Recommended
- Microsoft Visual C++ Redistributable 2015-2022 x64
- VS Code with the Jarvis workspace open

If Piper ever starts and immediately exits, or shows a Windows runtime error, install the Microsoft Visual C++ Redistributable first. That is the most common missing system dependency for Windows executables in this setup.

## 2. Folder layout used by Jarvis

The backend expects the following local assets:

- `jarvis/backend/.env`
- `jarvis/backend/piper.exe`
- `jarvis/backend/models/piper/en_US-ryan-high.onnx`
- `jarvis/backend/models/piper/en_US-ryan-high.onnx.json`

The exact filenames matter. Piper will not work correctly if the `.onnx.json` metadata file is missing or renamed.

## 3. Install Ollama on Windows

### Option A: Official installer

1. Open the Ollama download page in your browser:
   - https://ollama.com/download
2. Download the Windows installer.
3. Run the installer and accept the defaults.
4. After installation, open a new PowerShell window.
5. Verify Ollama is reachable:

```powershell
Invoke-WebRequest http://127.0.0.1:11434/api/tags
```

If Ollama is installed correctly and the service is running, you should get a JSON response instead of a connection error.

### Option B: If VS Code cannot find Ollama

Sometimes Ollama works in a normal PowerShell window but not inside the VS Code terminal because the PATH has not refreshed yet.

Use one of these fixes:

- Close and reopen VS Code
- Open a new terminal after installation
- Start Ollama from the Windows Start menu if it is not already running
- Use the full executable path in PowerShell if needed

The important thing is that the local service responds on `http://127.0.0.1:11434`.

## 4. Pull the Ollama model Jarvis uses

Jarvis is configured to use `llama3.2:3b`.

Run:

```powershell
ollama pull llama3.2:3b
```

Then verify the model list:

```powershell
ollama list
```

You should see `llama3.2:3b` in the installed models.

### Important note

Do not switch the backend to `llama3.2:3b-instruct` unless you also install that exact model. The verified Jarvis setup uses `llama3.2:3b`.

## 5. Download Piper for Windows

### Download the binary

1. Go to the Piper releases page:
   - https://github.com/rhasspy/piper/releases
2. Download the Windows x64 release asset.
3. Extract the archive into `jarvis/backend/`.
4. Make sure `piper.exe` is present at:

```text
jarvis/backend/piper.exe
```

If you keep Piper in a different folder, update `PIPER_BINARY_PATH` in `.env` accordingly.

### Verify Piper starts

From `jarvis/backend` run:

```powershell
.\piper.exe --help
```

If the binary opens and prints help text, the executable is installed correctly.

## 6. Download the Ryan voice model for Piper

Jarvis is validated with the Ryan English voice.

### Required files

Place both files in:

```text
jarvis/backend/models/piper/
```

The files are:

- `en_US-ryan-high.onnx`
- `en_US-ryan-high.onnx.json`

### Download from Hugging Face

Use the Hugging Face Piper voice repository:

- https://huggingface.co/rhasspy/piper-voices

The Ryan voice path is typically under the `en/en_US/ryan/high/` directory.

A working download pattern is:

```powershell
Invoke-WebRequest -UseBasicParsing -Uri "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/high/en_US-ryan-high.onnx?download=true" -OutFile ".\models\piper\en_US-ryan-high.onnx"
Invoke-WebRequest -UseBasicParsing -Uri "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/high/en_US-ryan-high.onnx.json?download=true" -OutFile ".\models\piper\en_US-ryan-high.onnx.json"
```

### Why the JSON file matters

The `.onnx` file is the voice model itself, but Piper also needs the matching `.onnx.json` metadata file. Jarvis previously crashed until that metadata file was restored.

If the JSON file is missing, Piper may fail even when the `.onnx` model file is present.

## 7. Configure Jarvis `.env`

Open `jarvis/backend/.env` and confirm these values:

```env
PIPER_BINARY_PATH=jarvis/backend/piper.exe
PIPER_MODEL_PATH=jarvis/backend/models/piper/en_US-ryan-high.onnx
OLLAMA_MODEL=llama3.2:3b
```

### Notes

- `PIPER_BINARY_PATH` must point to the actual executable.
- `PIPER_MODEL_PATH` must point to the Ryan `.onnx` file.
- The `.onnx.json` metadata file is loaded by Piper from the same folder.
- If you move the files, update the paths in `.env`.

## 8. Sanity-check the full voice stack

### Check Ollama

```powershell
Invoke-WebRequest http://127.0.0.1:11434/api/tags
```

### Check Piper binary

```powershell
.\piper.exe --help
```

### Check direct Piper synthesis

From `jarvis/backend`, run a simple text-to-speech test using the Ryan model:

```powershell
.\piper.exe -m .\models\piper\en_US-ryan-high.onnx -f .\piper_test.wav
```

If you see a valid WAV file created, the Piper binary and voice files are working together.

### Check Jarvis validation

Run the backend validation suite:

```powershell
python scripts\validation_runner.py --scenario all
```

Expected result:

- Ollama model check passes
- Silence test passes
- Interruption path passes
- Piper synthesis path passes
- Normal exchange may still require actual live speech for a meaningful conversational test

## 9. Recommended file placement summary

```text
Jarvis/
└─ jarvis/
   └─ backend/
      ├─ .env
      ├─ piper.exe
      └─ models/
         └─ piper/
            ├─ en_US-ryan-high.onnx
            └─ en_US-ryan-high.onnx.json
```

## 10. Troubleshooting

### Ollama works in PowerShell but not in VS Code

This is usually a PATH refresh issue.

Fixes:

- Restart VS Code
- Open a new terminal
- Verify Ollama is running as a service
- Use the full executable path if needed

### Piper crashes or exits immediately

Most likely causes:

- Missing `en_US-ryan-high.onnx.json`
- Wrong `PIPER_MODEL_PATH`
- Missing VC++ runtime
- Wrong binary path

Check that both voice files are in the same folder and that the paths in `.env` match exactly.

### Jarvis says no speech turn was detected

That is usually a runtime validation issue, not a Piper issue.

It means the system did not receive actual speech input during the capture window.

### Diagnostic queue stalls during simulation

The turn simulator can stall if the queue is too small and no consumer drains it fast enough.

Use a larger queue headroom for the diagnostic runner, or add a consumer that drains audio promptly.

## 11. Phase 3B.8 readiness note

The runtime is already working end to end. This guide is for getting the local Ollama and Piper pieces into the exact working state used by Jarvis validation.

The current audit verdict remains:

- **Conditionally Stable**

That means the architecture is sound, the dependencies are fixed, and the remaining work is live human-loop conversational refinement.
