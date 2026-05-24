# Getting Whisper.cpp Binary (whisper-cli.exe)

The model is downloaded successfully. Now you need the compiled Whisper.cpp binary.

## Option A: Download Pre-built Binary (Fastest)

### Windows 10/11 x64

1. Visit: https://github.com/ggerganov/whisper.cpp/releases
2. Look for the latest release
3. Download one of these files:
   - `whisper-cli.exe` (if available)
   - Or build from source (see Option B)

4. Once downloaded, move it to:
   ```
   C:\Users\srisu\OneDrive\Desktop\Jarvis\jarvis\backend\whisper.cpp\bin\whisper-cli.exe
   ```

## Option B: Build from Source (10 minutes)

### Prerequisites
- Git (https://git-scm.com/download/win)
- Visual C++ Build Tools or MSVC

### Build Steps

```powershell
cd C:\Users\srisu\OneDrive\Desktop\Jarvis\jarvis\backend

# Clone the repo
git clone https://github.com/ggerganov/whisper.cpp.git whisper.cpp-src

# Build (requires C++ compiler)
cd whisper.cpp-src
make

# Copy binary
copy .\main.exe ..\whisper.cpp\bin\whisper-cli.exe

# Clean up
cd ..
rmdir whisper.cpp-src /s
```

## Option C: Use Docker (Alternative)

If you have Docker installed, you can run Whisper in a container.
Contact the development team for Docker setup instructions.

## After Obtaining whisper-cli.exe

1. Verify the file exists:
   ```powershell
   Get-Item C:\Users\srisu\OneDrive\Desktop\Jarvis\jarvis\backend\whisper.cpp\bin\whisper-cli.exe
   ```

2. Run diagnostics to confirm:
   ```powershell
   cd C:\Users\srisu\OneDrive\Desktop\Jarvis\jarvis\backend
   venv\Scripts\python test_stt_diagnostics.py
   ```

3. Start the backend:
   ```powershell
   cd C:\Users\srisu\OneDrive\Desktop\Jarvis\jarvis\backend
   venv\Scripts\python -m uvicorn app.main:app --reload
   ```

## Troubleshooting

**"whisper-cli.exe: command not found"**
- Verify the file is at the correct path
- Try Option B to rebuild from source

**"Downloaded file doesn't execute"**
- File might be for the wrong architecture (ARM vs x86_64)
- Try Option B to build for your specific machine

**"Build fails with 'make' not found"**
- Install MinGW or MSVC Build Tools
- Or use WSL (Windows Subsystem for Linux) for building

## Current Status

✓ Whisper model: **Downloaded** (141.1 MB)
✗ Whisper binary: **Pending** (need to download or build)

Once binary is in place, the STT service validation will pass and voice transcription will work.
