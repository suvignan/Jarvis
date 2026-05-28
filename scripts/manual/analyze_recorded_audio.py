#!/usr/bin/env python3
"""
Analyze the browser-recorded WAV file:
1. Load the 48kHz stereo WAV
2. Normalize to mono PCM16@16kHz
3. Compute RMS, peak, duration
4. Run Whisper
5. Compare against baseline
"""
import os
import sys
import json
import subprocess
from pathlib import Path
import numpy as np
import soundfile as sf
import matplotlib.pyplot as plt
from scipy import signal

# Paths
WORKSPACE = Path("c:/Users/srisu/OneDrive/Desktop/Jarvis")
RECORDED_FILE = Path("c:/Users/srisu/Downloads/recording.webm")  # Actually WAV
NORMALIZED_OUTPUT = WORKSPACE / "jarvis/backend/runtime/audio/input/normalized" / "recorded_normalized.wav"
WHISPER_BIN = WORKSPACE / "jarvis/backend/whisper.cpp/bin/Release/main.exe"
PLOTS_DIR = WORKSPACE / "jarvis/backend/runtime/audio/analysis_plots"
PLOTS_DIR.mkdir(parents=True, exist_ok=True)

# Baseline forensics from earlier normalized test
BASELINE_FORENSICS = {
    "sample_rate": 16000,
    "channels": 1,
    "duration_ms": 4992,
    "rms": 0.0028,
    "peak": 0.0199,
    "bit_depth": 16,
    "file_size": 159872
}

print("=" * 80)
print("AUDIO ANALYSIS: Browser Recording (Turn 4)")
print("=" * 80)

# Step 1: Load and inspect raw recording
print("\n[STEP 1] Loading raw recording...")
try:
    audio, sr = sf.read(RECORDED_FILE)
    print(f"✓ Loaded: shape={audio.shape}, sample_rate={sr}, dtype={audio.dtype}")
except Exception as e:
    print(f"✗ Failed to load: {e}")
    sys.exit(1)

# Verify it's 48kHz stereo as expected
if sr != 48000:
    print(f"⚠ WARNING: Sample rate is {sr}, expected 48000")
if audio.ndim != 2 or audio.shape[1] != 2:
    print(f"⚠ WARNING: Shape is {audio.shape}, expected (N, 2) for stereo")

# Step 2: Resample to 16kHz and convert to mono
print("\n[STEP 2] Normalizing: 48kHz stereo → 16kHz mono...")
try:
    # Convert to mono (average channels)
    if audio.ndim == 2:
        audio_mono = np.mean(audio, axis=1)
    else:
        audio_mono = audio
    print(f"  → Converted to mono: shape={audio_mono.shape}")
    
    # Resample 48kHz → 16kHz (factor = 1/3)
    num_samples_16k = int(len(audio_mono) * 16000 / sr)
    audio_16k = signal.resample(audio_mono, num_samples_16k)
    print(f"  → Resampled to 16kHz: shape={audio_16k.shape}")
    
    # Ensure float32 for soundfile
    audio_16k = audio_16k.astype(np.float32)
    
    # Save normalized WAV (soundfile auto-scales float32 to int16 on write)
    NORMALIZED_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    sf.write(NORMALIZED_OUTPUT, audio_16k, 16000, subtype='PCM_16')
    print(f"✓ Saved normalized: {NORMALIZED_OUTPUT}")
    
except Exception as e:
    print(f"✗ Normalization failed: {e}")
    sys.exit(1)

# Step 3: Compute forensics
print("\n[STEP 3] Computing forensics...")
try:
    # RMS
    rms = np.sqrt(np.mean(audio_16k ** 2))
    
    # Peak
    peak = np.max(np.abs(audio_16k))
    
    # Duration
    duration_ms = len(audio_16k) / 16000 * 1000
    
    # File size
    file_size = NORMALIZED_OUTPUT.stat().st_size
    
    forensics = {
        "sample_rate": 16000,
        "channels": 1,
        "duration_ms": round(duration_ms, 2),
        "rms": float(rms),
        "peak": float(peak),
        "bit_depth": 16,
        "file_size": file_size
    }
    
    print(f"  Sample Rate:  {forensics['sample_rate']} Hz")
    print(f"  Channels:     {forensics['channels']}")
    print(f"  Duration:     {forensics['duration_ms']} ms")
    print(f"  RMS:          {forensics['rms']:.6f}")
    print(f"  Peak:         {forensics['peak']:.6f}")
    print(f"  Bit Depth:    {forensics['bit_depth']}")
    print(f"  File Size:    {forensics['file_size']} bytes")
    
except Exception as e:
    print(f"✗ Forensics computation failed: {e}")
    sys.exit(1)

# Step 4: Compare against baseline
print("\n[STEP 4] Baseline comparison...")
print(f"  Metric       │ Baseline  │ Current   │ Change")
print(f"  ─────────────┼───────────┼───────────┼──────────")
print(f"  RMS          │ {BASELINE_FORENSICS['rms']:.6f}  │ {forensics['rms']:.6f}  │ {forensics['rms'] / BASELINE_FORENSICS['rms']:.2f}x")
print(f"  Peak         │ {BASELINE_FORENSICS['peak']:.6f}  │ {forensics['peak']:.6f}  │ {forensics['peak'] / BASELINE_FORENSICS['peak']:.2f}x")
print(f"  Duration     │ {BASELINE_FORENSICS['duration_ms']:>7.1f} ms │ {forensics['duration_ms']:>7.1f} ms │")

# Step 5: Generate waveform plot
print("\n[STEP 5] Generating waveform plot...")
try:
    fig, axes = plt.subplots(2, 1, figsize=(14, 8))
    
    # Raw 48kHz stereo
    time_48k = np.arange(len(audio)) / sr
    axes[0].plot(time_48k, audio[:, 0], label='Ch1', alpha=0.7, linewidth=0.5)
    axes[0].plot(time_48k, audio[:, 1], label='Ch2', alpha=0.7, linewidth=0.5)
    axes[0].set_title("Raw Recording: 48kHz Stereo", fontsize=12, fontweight='bold')
    axes[0].set_xlabel("Time (s)")
    axes[0].set_ylabel("Amplitude")
    axes[0].legend()
    axes[0].grid(True, alpha=0.3)
    
    # Normalized 16kHz mono
    time_16k = np.arange(len(audio_16k)) / 16000
    axes[1].plot(time_16k, audio_16k, label='Normalized', alpha=0.8, linewidth=0.5, color='green')
    axes[1].axhline(y=rms, color='red', linestyle='--', label=f'RMS={rms:.6f}', linewidth=1)
    axes[1].axhline(y=-rms, color='red', linestyle='--', linewidth=1)
    axes[1].axhline(y=peak, color='orange', linestyle='--', label=f'Peak={peak:.6f}', linewidth=1)
    axes[1].axhline(y=-peak, color='orange', linestyle='--', linewidth=1)
    axes[1].set_title("Normalized: 16kHz Mono PCM16", fontsize=12, fontweight='bold')
    axes[1].set_xlabel("Time (s)")
    axes[1].set_ylabel("Amplitude")
    axes[1].legend()
    axes[1].grid(True, alpha=0.3)
    
    plt.tight_layout()
    plot_file = PLOTS_DIR / "waveform_comparison.png"
    plt.savefig(plot_file, dpi=100, bbox_inches='tight')
    print(f"✓ Saved waveform plot: {plot_file}")
    plt.close()
    
except Exception as e:
    print(f"⚠ Waveform plot failed: {e}")

# Step 6: Generate spectrogram
print("\n[STEP 6] Generating spectrogram...")
try:
    f, t, Sxx = signal.spectrogram(audio_16k, fs=16000, nperseg=512)
    
    fig, ax = plt.subplots(figsize=(14, 6))
    pcm = ax.pcolormesh(t, f, 10 * np.log10(Sxx + 1e-10), shading='gouraud', cmap='viridis')
    ax.set_ylabel('Frequency [Hz]')
    ax.set_xlabel('Time [s]')
    ax.set_title('Spectrogram: Normalized 16kHz Mono', fontsize=12, fontweight='bold')
    cbar = plt.colorbar(pcm, ax=ax, label='Power [dB]')
    plt.tight_layout()
    
    spec_file = PLOTS_DIR / "spectrogram.png"
    plt.savefig(spec_file, dpi=100, bbox_inches='tight')
    print(f"✓ Saved spectrogram: {spec_file}")
    plt.close()
    
except Exception as e:
    print(f"⚠ Spectrogram generation failed: {e}")

# Step 7: Run Whisper
print("\n[STEP 7] Running Whisper offline...")
try:
    if not WHISPER_BIN.exists():
        print(f"✗ Whisper binary not found: {WHISPER_BIN}")
        sys.exit(1)
    
    cmd = [
        str(WHISPER_BIN),
        str(NORMALIZED_OUTPUT),
        "--model", "tiny",
        "--language", "en",
        "--output_format", "json",
        "--output_dir", str(PLOTS_DIR)
    ]
    
    print(f"  Command: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    
    print(f"  Exit code: {result.returncode}")
    if result.stdout:
        print(f"  stdout: {result.stdout[:500]}")
    if result.stderr:
        print(f"  stderr: {result.stderr[:500]}")
    
    # Try to load the JSON output
    json_file = PLOTS_DIR / "recorded_normalized.json"
    whisper_result = None
    
    if json_file.exists():
        with open(json_file) as f:
            whisper_result = json.load(f)
        print(f"✓ Whisper output loaded: {json_file}")
    else:
        print(f"⚠ Whisper JSON not found at {json_file}")
        whisper_result = {"text": "[WHISPER_OUTPUT_JSON_NOT_FOUND]", "error": True}
    
except subprocess.TimeoutExpired:
    print("✗ Whisper timed out after 60s")
    whisper_result = {"text": "[TIMEOUT]", "error": True}
except Exception as e:
    print(f"✗ Whisper execution failed: {e}")
    whisper_result = {"text": f"[ERROR: {e}]", "error": True}

# Step 8: Final report
print("\n" + "=" * 80)
print("FINAL REPORT")
print("=" * 80)

print("\n[FORENSICS]")
print(json.dumps(forensics, indent=2))

print("\n[WHISPER RESULT]")
if whisper_result and "text" in whisper_result:
    print(f"  Transcript: {whisper_result['text']}")
    if len(whisper_result.get('text', '')) == 0:
        print("  ⚠ Empty transcript")
    elif whisper_result.get('text') == "[BLANK_AUDIO]":
        print("  ⚠ Whisper detected blank audio")
    else:
        print(f"  ✓ Non-empty transcript ({len(whisper_result['text'])} chars)")
else:
    print(f"  Error: {whisper_result}")

print("\n[COMPARISON vs BASELINE]")
print(f"  RMS Improvement:  {forensics['rms'] / BASELINE_FORENSICS['rms']:.2f}x (higher is better)")
print(f"  Peak Improvement: {forensics['peak'] / BASELINE_FORENSICS['peak']:.2f}x (higher is better)")
print(f"  Duration:         {forensics['duration_ms']:.1f}ms (baseline: {BASELINE_FORENSICS['duration_ms']}ms)")

# Determine pass/fail
threshold_rms_improvement = 1.5  # Need at least 50% more RMS than baseline
threshold_transcript = 10  # Need at least some non-empty output

rms_improvement = forensics['rms'] / BASELINE_FORENSICS['rms']
transcript_len = len(whisper_result.get('text', '')) if whisper_result and 'text' in whisper_result else 0

print("\n[VALIDATION]")
if rms_improvement >= threshold_rms_improvement:
    print(f"  ✓ RMS improved by {rms_improvement:.2f}x (threshold: {threshold_rms_improvement}x)")
else:
    print(f"  ✗ RMS only improved by {rms_improvement:.2f}x (threshold: {threshold_rms_improvement}x)")

if transcript_len > 0 and transcript_len != len("[BLANK_AUDIO]"):
    print(f"  ✓ Whisper produced non-empty transcript ({transcript_len} chars)")
else:
    print(f"  ✗ Whisper produced empty or blank result ({transcript_len} chars)")

if rms_improvement >= threshold_rms_improvement and transcript_len > threshold_transcript:
    print("\n✓✓✓ VALIDATION PASSED ✓✓✓")
    print("Browser capture quality is acceptable. Root cause likely in DSP constraints.")
else:
    print("\n✗ VALIDATION FAILED")
    print("Audio quality still degraded. Further investigation needed.")

print("\n" + "=" * 80)
