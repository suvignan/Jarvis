"""Direct STT test without FastAPI pipeline.

This script:
1. Loads a saved browser audio WAV file
2. Validates WAV format properties
3. Runs Whisper.cpp directly on it
4. Times each stage
5. Reports detailed diagnostics

Goal: Prove whether Whisper hangs on browser audio format.
"""

import struct
import subprocess
import sys
import time
from pathlib import Path


def validate_wav_file(audio_path: Path) -> dict:
    """Validate and extract WAV file properties."""
    if not audio_path.exists():
        print(f"❌ Audio file does not exist: {audio_path}")
        sys.exit(1)
    
    file_size = audio_path.stat().st_size
    print(f"📁 Audio file: {audio_path}")
    print(f"📊 File size: {file_size} bytes")
    
    if file_size < 44:
        print(f"❌ Audio file too small ({file_size} bytes), invalid WAV")
        sys.exit(1)
    
    try:
        with open(audio_path, 'rb') as f:
            # WAV header parsing
            riff_header = f.read(4)
            if riff_header != b'RIFF':
                print(f"❌ Not a valid WAV file (missing RIFF header)")
                sys.exit(1)
            
            file_size_field = struct.unpack('<I', f.read(4))[0]
            
            fmt_marker = f.read(4)
            if fmt_marker != b'WAVE':
                print(f"❌ Not a valid WAV file (missing WAVE marker)")
                sys.exit(1)
            
            # Find fmt chunk
            f.seek(12)
            chunk_id = f.read(4)
            while chunk_id and chunk_id != b'fmt ':
                chunk_size = struct.unpack('<I', f.read(4))[0]
                f.seek(f.tell() + chunk_size)
                chunk_id = f.read(4)
            
            if chunk_id != b'fmt ':
                print(f"❌ WAV fmt chunk not found")
                sys.exit(1)
            
            # Parse fmt chunk
            fmt_size = struct.unpack('<I', f.read(4))[0]
            audio_format = struct.unpack('<H', f.read(2))[0]
            channels = struct.unpack('<H', f.read(2))[0]
            sample_rate = struct.unpack('<I', f.read(4))[0]
            byte_rate = struct.unpack('<I', f.read(4))[0]
            block_align = struct.unpack('<H', f.read(2))[0]
            bit_depth = struct.unpack('<H', f.read(2))[0]
            
            if audio_format != 1:
                print(f"❌ WAV audio format {audio_format} not PCM (expected 1)")
                sys.exit(1)
            
            # Find data chunk to calculate duration
            f.seek(0)
            wav_data = f.read()
            data_idx = wav_data.find(b'data')
            if data_idx == -1:
                print(f"❌ WAV data chunk not found")
                sys.exit(1)
            
            data_size = struct.unpack('<I', wav_data[data_idx+4:data_idx+8])[0]
            duration_sec = data_size / (sample_rate * channels * bit_depth // 8) if (sample_rate * channels * bit_depth) > 0 else 0
            duration_ms = duration_sec * 1000
            
            props = {
                'sample_rate': sample_rate,
                'channels': channels,
                'duration_ms': duration_ms,
                'bit_depth': bit_depth,
                'file_size': file_size,
                'audio_format': audio_format,
                'byte_rate': byte_rate,
                'block_align': block_align,
            }
            
            print(f"✓ WAV Format Valid")
            print(f"  - Channels: {channels}")
            print(f"  - Sample Rate: {sample_rate} Hz")
            print(f"  - Bit Depth: {bit_depth} bits")
            print(f"  - Duration: {duration_ms:.1f} ms ({duration_sec:.2f}s)")
            print(f"  - Byte Rate: {byte_rate} bytes/sec")
            print(f"  - Block Align: {block_align}")
            print()
            
            return props
    except Exception as e:
        print(f"❌ Failed to parse WAV file: {e}")
        sys.exit(1)


def find_whisper_binary():
    """Find Whisper.cpp binary."""
    candidates = [
        Path("c:/Users/srisu/OneDrive/Desktop/Jarvis/jarvis/backend/whisper.cpp/bin/whisper-cli.exe"),
        Path("c:/Users/srisu/OneDrive/Desktop/Jarvis/jarvis/backend/whisper.cpp/bin/main.exe"),
        Path("c:/Users/srisu/OneDrive/Desktop/Jarvis/jarvis/backend/models/whisper.cpp/bin/main.exe"),
        Path("./whisper.cpp/bin/whisper-cli.exe"),
        Path("./whisper.cpp/bin/main.exe"),
        Path("./whisper/bin/main.exe"),
    ]
    
    for candidate in candidates:
        if candidate.exists():
            print(f"✓ Found Whisper binary: {candidate}")
            return candidate
    
    print(f"❌ Whisper.cpp binary not found. Checked:")
    for c in candidates:
        print(f"  - {c}")
    sys.exit(1)


def find_whisper_model():
    """Find Whisper model."""
    candidates = [
        Path("c:/Users/srisu/OneDrive/Desktop/Jarvis/jarvis/backend/models/whisper/ggml-base.en.bin"),
        Path("c:/Users/srisu/OneDrive/Desktop/Jarvis/jarvis/backend/models/whisper/ggml-base.bin"),
        Path("c:/Users/srisu/OneDrive/Desktop/Jarvis/jarvis/backend/models/whisper/ggml-tiny.bin"),
        Path("c:/Users/srisu/OneDrive/Desktop/Jarvis/jarvis/backend/whisper/models/ggml-tiny.bin"),
        Path("./models/whisper/ggml-tiny.bin"),
    ]
    
    for candidate in candidates:
        if candidate.exists():
            print(f"✓ Found Whisper model: {candidate}")
            print(f"  Size: {candidate.stat().st_size / (1024*1024):.1f} MB")
            return candidate
    
    print(f"❌ Whisper model not found. Checked:")
    for c in candidates:
        print(f"  - {c}")
    sys.exit(1)


def find_browser_audio():
    """Find or create a test audio file."""
    # First try to find existing browser audio
    audio_dir = Path("c:/Users/srisu/OneDrive/Desktop/Jarvis/jarvis/backend/runtime/audio")
    if audio_dir.exists():
        wav_files = list(audio_dir.glob("browser_audio_*.wav"))
        if wav_files:
            audio_file = sorted(wav_files, key=lambda p: p.stat().st_mtime, reverse=True)[0]
            print(f"✓ Found browser audio file: {audio_file}")
            print(f"  (from {len(wav_files)} total)")
            return audio_file
    
    # Fall back to test file
    test_wav = Path("c:/Users/srisu/OneDrive/Desktop/Jarvis/test_silence_1sec.wav")
    if test_wav.exists():
        print(f"✓ Using test audio file: {test_wav}")
        return test_wav
    
    print(f"❌ No audio files found")
    print(f"   Checked:")
    print(f"  - {audio_dir}")
    print(f"  - {test_wav}")
    sys.exit(1)


def run_whisper_direct(whisper_bin, whisper_model, audio_file, timeout_sec=60):
    """Run Whisper.cpp directly and time it."""
    output_prefix = Path("c:/Users/srisu/OneDrive/Desktop/Jarvis/direct_stt_output")
    output_prefix.parent.mkdir(parents=True, exist_ok=True)
    
    command = [
        str(whisper_bin),
        "-m", str(whisper_model),
        "-f", str(audio_file),
        "-otxt",
        "-of", str(output_prefix),
        "-l", "en",
    ]
    
    print(f"🚀 Running Whisper.cpp with timeout={timeout_sec}s...")
    print(f"   Command: {' '.join(command)}")
    print()
    
    t_start = time.time()
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        elapsed = time.time() - t_start
        
        print(f"⏱️  Whisper completed in {elapsed:.2f}s")
        print(f"   Return code: {completed.returncode}")
        
        if completed.returncode != 0:
            print(f"   stderr: {completed.stderr[:500]}")
            print(f"   stdout: {completed.stdout[:500]}")
            sys.exit(1)
        
        output_file = output_prefix.with_suffix(".txt")
        if output_file.exists():
            transcript = output_file.read_text(encoding="utf-8", errors="replace")
            print(f"✓ Transcript:")
            print(f"   {transcript[:200]}")
            if len(transcript) > 200:
                print(f"   ... ({len(transcript)} total chars)")
            return transcript
        else:
            print(f"❌ Output file not created: {output_file}")
            sys.exit(1)
            
    except subprocess.TimeoutExpired:
        elapsed = time.time() - t_start
        print(f"❌ Whisper timed out after {elapsed:.2f}s (limit={timeout_sec}s)")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Failed to run Whisper: {e}")
        sys.exit(1)


def main():
    print("=" * 70)
    print("DIRECT STT TEST - Whisper.cpp Diagnostic")
    print("=" * 70)
    print()
    
    # Find components
    whisper_bin = find_whisper_binary()
    whisper_model = find_whisper_model()
    audio_file = find_browser_audio()
    print()
    
    # Validate audio
    wav_props = validate_wav_file(audio_file)
    
    # Run Whisper
    transcript = run_whisper_direct(whisper_bin, whisper_model, audio_file, timeout_sec=60)
    
    print()
    print("=" * 70)
    print("✓ SUCCESS - Whisper.cpp works on browser audio")
    print("=" * 70)


if __name__ == "__main__":
    main()
