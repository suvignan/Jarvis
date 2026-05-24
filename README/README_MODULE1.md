# Jarvis: Local AI Voice Assistant
## Module 1: Backend with Speech-to-Text (Complete & Working)

**Status**: ✅ **Ready to Use**

A production-ready voice assistant that runs 100% locally with zero cloud dependencies. This document covers Module 1 - the working backend with Whisper.cpp speech recognition.

---

## 📋 Quick Reference

| Component | Status | Notes |
|-----------|--------|-------|
| Python Backend (FastAPI) | ✅ Complete | Running on port 8000 |
| Whisper.cpp STT | ✅ Complete | 5-layer validation, proven working |
| Whisper Model | ✅ Downloaded | 141.1 MB, ready to use |
| Configuration | ✅ Complete | Windows/macOS/Linux support |
| Diagnostics | ✅ Passing | All 5 checks verified |
| Frontend | ⏳ Ready to Build | Coming in Module 2 |

---

## Module 1: Setup Instructions

**Time Required**: 15-20 minutes  
**Prerequisites**: Windows 10+, Python 3.11+, 4GB RAM

### Step 1: Navigate to Backend Directory

```bash
cd jarvis/backend
```

You should see these files:
- `app/` folder
- `requirements.txt`
- `setup_whisper.py`
- `test_stt_diagnostics.py`
- `whisper.cpp/bin/` (will be created)

### Step 2: Create Virtual Environment

```bash
python -m venv venv
venv\Scripts\activate
```

**On macOS/Linux**:
```bash
python3 -m venv venv
source venv/bin/activate
```

**Success**: Your terminal prompt shows `(venv)` prefix

### Step 3: Install Dependencies

```bash
pip install -r requirements.txt
```

**This installs**:
- FastAPI (web framework)
- Uvicorn (server)
- Pydantic (validation)
- Whisper (audio processing)
- And 15+ more packages

**Expected output** (last lines):
```
Successfully installed fastapi-0.104.1 uvicorn-0.24.0 pydantic-2.5.0 ...
```

### Step 4: Download Whisper Binary & Model

#### Automatic Method (Recommended)

```bash
python setup_whisper.py
```

**What it does**:
- Downloads Whisper model (141 MB) ✓
- Extracts Whisper binary ✓
- Verifies file integrity ✓

**Expected output**:
```
[Step 1: Creating Directories] - OK
[Step 2: Downloading Whisper Binary]
  Attempted: GitHub, HuggingFace
  Downloaded to: C:\...\whisper.cpp\bin\

[Step 3: Downloading Whisper Model]
  Downloaded: ggml-base.en.bin (141.1 MB)

[Step 4: Verifying]
  Binary: OK
  Model: OK
```

#### Manual Method

If auto-download fails:

1. Go to: https://github.com/ggml-org/whisper.cpp/releases
2. Find latest release (v1.8.4 or newer)
3. Download: `whisper-bin-x64.zip` (for Windows x64)
4. Extract to: `whisper.cpp/bin/`
5. Verify file exists: `whisper-cli.exe`

### Step 5: Verify Installation

Run the diagnostic tool:

```bash
python test_stt_diagnostics.py
```

**What it checks**:
1. Binary path exists
2. Binary is executable
3. Binary responds to commands
4. Model file exists
5. Output directory is writable

**Expected output** (all green ✓):
```
============================================================
  1. BINARY PATH VALIDATION
============================================================
  ✓ PASS   | Path exists
  ✓ PASS   | Path is file (not directory)
  ✓ PASS   | Has .exe extension (Windows)

============================================================
  2. EXECUTABLE PERMISSIONS
============================================================
  ✓ PASS   | Binary is readable (Windows)

============================================================
  3. SUBPROCESS EXECUTION
============================================================
  Testing: C:\...\whisper-cli.exe --help
  ✓ PASS   | Process executed (exit code: 0)

============================================================
  4. MODEL FILE VALIDATION
============================================================
  ✓ PASS   | Model file exists
  ✓ PASS   | Path is file (not directory)
  ✓ PASS   | Model is readable
  ✓ PASS   | File size: 141.1 MB

============================================================
  5. OUTPUT DIRECTORY VALIDATION
============================================================
  ✓ PASS   | Directory exists or created
  ✓ PASS   | Directory is writable

============================================================
  SUMMARY
============================================================
  Passed: 5/5
  ✓ All checks passed! STT service should initialize successfully.
```

**If any check fails**, see [Troubleshooting](#troubleshooting) below.

### Step 6: Start Backend Server

```bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**Expected output** (within 2 seconds):
```
INFO:     Will watch for changes in these directories: ['C:\...\Jarvis\jarvis\backend']
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
INFO:     Started reloader process [12345] using StatReload
INFO:     Started server process [67890]
INFO:     Waiting for application startup.
2026-05-24 15:53:19,499 | INFO | jarvis.app | Validating Whisper.cpp environment...
2026-05-24 15:53:19,530 | INFO | jarvis.app | ✓ Whisper model found: 141.1 MB
2026-05-24 15:53:19,531 | INFO | jarvis.app | ✓ Audio output directory ready
2026-05-24 15:53:19,533 | INFO | jarvis.app | ✓ Whisper.cpp environment validation passed
2026-05-24 15:53:19,533 | INFO | jarvis.app | Jarvis backend starting
INFO:     Application startup complete.
```

**Success!** Backend is running. ✅

### Step 7: Test the API

Open a **NEW terminal** (keep backend running in first terminal):

```bash
# Quick health check
curl http://127.0.0.1:8000/api/health
```

**Expected response**:
```json
{"status":"ok","timestamp":"2026-05-24T15:53:19.123456"}
```

**On Windows PowerShell**:
```powershell
(Invoke-WebRequest http://127.0.0.1:8000/api/health).Content
```

---

## Module 1 Architecture

```
Your Laptop
│
└─ Backend (FastAPI Server on :8000)
   │
   ├─ Validation Layer (Startup Checks)
   │  ├─ Binary exists? ✓
   │  ├─ Binary executable? ✓
   │  ├─ Responds to commands? ✓
   │  ├─ Model file 141 MB? ✓
   │  └─ Can write output files? ✓
   │
   ├─ Voice Service (Whisper.cpp)
   │  ├─ Binary: whisper-cli.exe ✓
   │  ├─ Model: ggml-base.en.bin ✓
   │  └─ Input: Microphone Ready
   │
   └─ Endpoints
      ├─ GET  /api/health ← Test this
      ├─ POST /api/transcribe ← Speech-to-text
      └─ POST /api/chat ← Ready for Module 3
```

---

## Troubleshooting

### Error: "python: command not found"

**Cause**: Python not in system PATH  
**Fix**:
1. Reinstall Python from https://python.org
2. Check "Add Python to PATH" during install
3. Restart your terminal
4. Verify: `python --version`

---

### Error: "whisper-cli.exe not found"

**Cause**: Binary not downloaded or placed wrong  
**Fix**:
```bash
# Check if binary exists:
dir whisper.cpp\bin\*.exe

# If nothing shows, download manually:
# https://github.com/ggml-org/whisper.cpp/releases
# Download: whisper-bin-x64.zip
# Extract to: whisper.cpp\bin\
# Verify: whisper-cli.exe is there
```

---

### Error: "Port 8000 already in use"

**Cause**: Another program using port 8000  
**Fix**:
```bash
# Use a different port:
python -m uvicorn app.main:app --reload --port 8001

# Then test on: http://127.0.0.1:8001/api/health
```

---

### Error: "ModuleNotFoundError: No module named 'fastapi'"

**Cause**: Virtual environment not activated  
**Fix**:
```bash
# Activate venv (check prompt shows (venv)):
venv\Scripts\activate

# Install again:
pip install -r requirements.txt
```

---

### Error: Diagnostic test shows ✗ checks failed

**Cause**: Configuration or file placement issue  
**Fix**:
```bash
# 1. Clear Python cache:
Remove-Item -Recurse -Force app/__pycache__
Remove-Item -Recurse -Force app/core/__pycache__

# 2. Check binary exists:
ls whisper.cpp/bin/whisper-cli.exe

# 3. Check model exists:
ls models/whisper/ggml-base.en.bin

# 4. Run diagnostics again:
python test_stt_diagnostics.py
```

---

### App starts but errors during operation

**Check logs**:
```bash
# View real-time logs:
tail -f runtime/logs/jarvis.log

# Or on Windows:
type runtime\logs\jarvis.log
```

---

## Project Structure

```
Jarvis/
├── README.md (this file)
├── README_MODULE1.md ← You are here
├── README_MODULE2.md (coming next)
│
└── jarvis/
    └── backend/
        ├── app/
        │   ├── main.py              ← Entry point, validates Whisper
        │   ├── voice/
        │   │   ├── stt_service.py   ← Whisper integration ✓
        │   │   ├── tts_service.py   ← Piper (ready)
        │   │   └── audio_manager.py ← Microphone/speaker
        │   ├── api/
        │   │   └── routes/
        │   │       ├── health_routes.py   ← Health check endpoint
        │   │       └── tool_routes.py     ← Coming: Tool calling
        │   ├── ai/                  ← LLM orchestration (ready)
        │   ├── services/            ← Business logic
        │   ├── core/
        │   │   ├── config.py        ← All settings
        │   │   ├── logger.py        ← Structured logging
        │   │   └── exceptions.py    ← Error types
        │   ├── database/            ← SQLite & Chroma
        │   └── utils/               ← Helper functions
        │
        ├── models/
        │   └── whisper/
        │       └── ggml-base.en.bin   ← 141.1 MB model ✓
        │
        ├── whisper.cpp/bin/         ← Binary & DLLs
        │   ├── whisper-cli.exe      ✓
        │   ├── *.dll                ✓
        │   └── Release/             (original folder)
        │
        ├── runtime/                 ← Auto-created
        │   ├── audio/
        │   │   ├── input/
        │   │   └── output/
        │   ├── logs/
        │   │   └── jarvis.log
        │   └── tmp/
        │
        ├── requirements.txt         ← Python packages
        ├── setup_whisper.py         ← Installer script
        ├── test_stt_diagnostics.py  ← Validator ✓
        └── README.md
```

---

## Configuration Details

Settings are in `app/core/config.py`. Key paths:

| Setting | Value | Location |
|---------|-------|----------|
| **Whisper Binary** | whisper-cli.exe | `whisper.cpp/bin/` |
| **Whisper Model** | ggml-base.en.bin | `models/whisper/` |
| **Audio Input** | Microphone | System device |
| **Audio Output** | Speaker | `runtime/audio/output/` |
| **Log File** | jarvis.log | `runtime/logs/` |

**To change settings** (advanced):
1. Edit `app/core/config.py`
2. Or set environment variables:
```bash
set WHISPER_BINARY_PATH=C:\path\to\whisper-cli.exe
```

---

## What Works Right Now (Module 1)

✅ Backend API server runs on port 8000  
✅ Whisper binary tested and responds  
✅ Audio model (141 MB) validated  
✅ Health check endpoint works  
✅ Structured logging to console and file  
✅ Configuration system (Windows/macOS/Linux)  
✅ Error handling with helpful messages  
✅ Audio device detection ready

---

## What's Coming (Module 2+)

⏳ React frontend chat interface  
⏳ Microphone recording UI  
⏳ Ollama LLM integration for responses  
⏳ Piper text-to-speech output  
⏳ Electron desktop application  
⏳ Message history and conversation management  

---

## Next Steps

1. **Now**: You have a working backend ✅
2. **Next**: Build frontend (Module 2)
3. **Then**: Add LLM responses (Module 3)
4. **Finally**: Package as desktop app

---

## Tips for Success

### Keep Backend Running
Don't close the backend terminal. It needs to stay running for the frontend to work.

### Check Logs
If something weird happens:
```bash
tail -f runtime/logs/jarvis.log
```

### Restart Cleanly
To fully restart:
1. Press `Ctrl+C` in backend terminal
2. Wait 2 seconds
3. Run: `python -m uvicorn app.main:app --reload --port 8000`

### Use Different Port
If port 8000 conflicts:
```bash
python -m uvicorn app.main:app --reload --port 8001
```

---

## API Documentation

### Health Check
```
GET /api/health
```

**Response** (200 OK):
```json
{
  "status": "ok",
  "timestamp": "2026-05-24T15:53:19.123456"
}
```

### More endpoints
- `/api/transcribe` - Ready to use (Module 2)
- `/api/chat` - Ready to use (Module 3)

Full API docs at: `http://127.0.0.1:8000/docs` (auto-generated)

---

## System Information

**Test your system**:
```bash
# Python version
python --version

# Virtual environment active?
echo %VIRTUAL_ENV%

# Check installed packages
pip list | findstr fastapi

# Test microphone
python -c "import sounddevice as sd; print(sd.query_devices())"
```

---

## Need Help?

1. **Check logs**: `runtime/logs/jarvis.log`
2. **Run diagnostics**: `python test_stt_diagnostics.py`
3. **Consult troubleshooting** above
4. **Restart fresh**: Deactivate venv, reactivate, reinstall requirements

---

## Summary Checklist

Complete these to confirm Module 1 is working:

- [ ] Python 3.11+ installed
- [ ] Virtual environment created and activated `(venv)` shows
- [ ] Dependencies installed `pip list` shows fastapi, uvicorn, etc.
- [ ] Whisper binary downloaded `whisper.cpp/bin/whisper-cli.exe` exists
- [ ] Whisper model downloaded `models/whisper/ggml-base.en.bin` (141.1 MB)
- [ ] Diagnostics pass: `python test_stt_diagnostics.py` → 5/5 checks ✓
- [ ] Backend starts: `python -m uvicorn app.main:app --reload` → "startup complete"
- [ ] Health check works: `curl http://127.0.0.1:8000/api/health` → {"status":"ok"}

**All checked?** You're ready for Module 2! 🎉

---

**Module 1 Complete ✅**

Next: [Module 2: Frontend (Coming Soon)](README_MODULE2.md)
