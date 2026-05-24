# 🎤 Jarvis Quick Reference Card

## Get Started in 3 Steps

### Step 1: Download Whisper Binary (2 min)
```
Visit: https://github.com/ggerganov/whisper.cpp/releases
Download: whisper-cli.exe
Save to: jarvis\backend\whisper.cpp\bin\whisper-cli.exe
```

### Step 2: Verify & Run Backend (2 min)
```powershell
cd jarvis\backend
venv\Scripts\python test_stt_diagnostics.py        # Verify OK
python -m uvicorn app.main:app --reload --port 8000
```

### Step 3: Start & Use (5 min)
```powershell
# Terminal 2
cd jarvis\frontend
npm run dev

# Browser: http://localhost:3000
# Click mic → Speak → Done!
```

---

## Key Files

| File | Purpose |
|------|---------|
| `README.md` | Project overview & quick start |
| `SETUP_STATUS.md` | Detailed status & troubleshooting |
| `jarvis/backend/README.md` | Backend architecture & API |
| `jarvis/frontend/README.md` | Frontend components & setup |
| `jarvis/backend/WHISPER_SETUP_GUIDE.md` | Whisper-specific help |

---

## Helpful Commands

### Backend Diagnostics
```powershell
# Check all validations
cd jarvis\backend
venv\Scripts\python test_stt_diagnostics.py

# View logs
Get-Content logs/jarvis.log -Tail 50 -Wait

# Test backend health
curl http://127.0.0.1:8000/api/health
```

### Frontend
```powershell
cd jarvis/frontend
npm run dev              # Dev server
npm run build            # Production build
npm run electron         # Desktop app
```

---

## Current Status

✅ Backend code - Complete  
✅ Frontend code - Complete  
✅ STT validation - Complete & working  
✅ Whisper model - Downloaded (141 MB)  
⏳ Whisper binary - Get via Option 1 or 2 above  

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Backend won't start | Get Whisper binary (see Step 1) |
| Diagnostics show errors | Run Step 1 above |
| Microphone not working | Check Windows sound settings |
| Frontend page blank | Ensure `npm run dev` is running |
| Slow transcription | Normal first time; models cache after |

---

## Architecture

```
User speaks → Microphone
    ↓
Whisper.cpp (speech-to-text)
    ↓
Ollama LLM (AI response)
    ↓
Piper TTS (text-to-speech)
    ↓
Speaker output
```

---

## API Reference

```bash
# Health check
GET http://127.0.0.1:8000/api/health

# Transcribe audio
POST http://127.0.0.1:8000/api/voice/transcribe

# Generate speech
POST http://127.0.0.1:8000/api/voice/synthesize

# Chat with AI
POST http://127.0.0.1:8000/api/chat/message
```

---

## Configuration

Edit: `jarvis/backend/app/core/config.py`

Key variables:
- `whisper_binary_path` - STT binary location
- `whisper_model_path` - STT model location
- `ollama_model` - AI model (default: llama3.2:3b-instruct)
- `log_level` - Logging verbosity

---

## Performance Tips

1. **First run is slow** (models loading) - Normal!
2. **Enable GPU** if available:
   ```env
   WHISPER_USE_GPU=true
   ```
3. **Use smaller models** for faster response
4. **Minimize background apps** - AI needs CPU/RAM

---

## Resources

- Whisper: https://github.com/ggerganov/whisper.cpp
- Ollama: https://ollama.ai/
- Piper: https://github.com/rhasspy/piper
- FastAPI: https://fastapi.tiangolo.com/
- React: https://react.dev/

---

## Expected Behavior

### First Run
1. Backend starts → validates Whisper → Ready
2. Frontend loads → connects to API → Ready
3. Browser opens → chat interface shown → Ready
4. Click mic → records audio (~5s) → Ready
5. Hit transcribe → waits 10-30s → Ready
6. AI responds → plays audio → Ready
7. Chat continues naturally ✓

### Subsequent Runs
- Faster (models stay in memory)
- 5-20 seconds per message
- Smooth conversation flow

---

## One-Time Setup Checklist

- [ ] Got Whisper binary (Step 1 above)
- [ ] Backend verification passed (`test_stt_diagnostics.py`)
- [ ] Backend running on port 8000
- [ ] Frontend running on port 3000
- [ ] Browser opened to http://localhost:3000
- [ ] Microphone permission granted
- [ ] First message sent successfully

**✅ If all checked**: You're ready to use Jarvis!

---

## Emergency Exit

```powershell
# Stop backend
Ctrl+C (in backend terminal)

# Stop frontend
Ctrl+C (in frontend terminal)

# Kill process if stuck
taskkill /PID <pid> /F
```

---

## Quick Wins

Once running, try these:
- "Hello, what's your name?" → Intro
- "What is 2+2?" → Math
- "Tell me a joke" → Entertainment
- "How do I make pasta?" → Recipe
- "Translate 'hello' to Spanish" → Language

---

## Pro Tips

1. **Hot reload** - Code changes apply instantly (dev mode)
2. **Browser DevTools** - F12 to debug frontend
3. **Backend logs** - `logs/jarvis.log` shows everything
4. **Faster setup** - Download binary (Option 1) vs build (Option 2)
5. **Custom models** - Edit config to use different Whisper/Ollama models

---

**Questions? Check:**
1. `README.md` - Overview
2. `SETUP_STATUS.md` - Detailed guide  
3. `jarvis/backend/README.md` - Backend details
4. `jarvis/backend/WHISPER_SETUP_GUIDE.md` - Whisper help

**Ready? Start with Step 1 above! 🎤**
