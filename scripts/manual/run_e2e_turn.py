#!/usr/bin/env python3
"""Execute one end-to-end voice turn via POST to /api/voice/turn with pre-recorded audio."""
import json
import base64
from pathlib import Path

# Read the recording
recording_path = Path(r'c:\Users\srisu\Downloads\recording.webm')
with open(recording_path, 'rb') as f:
    audio_b64 = base64.b64encode(f.read()).decode('ascii')

# Build request payload
payload = {
    'capture_seconds': 5,
    'playback': False,
    'language': 'en',
    'audio_data': audio_b64
}

# Make request
import requests
try:
    resp = requests.post(
        'http://127.0.0.1:8002/api/voice/turn',
        json=payload,
        timeout=180
    )
    
    print(f"Status: {resp.status_code}")
    
    # Parse response
    result = resp.json()
    
    # Print results
    print("\n" + "="*80)
    print("VOICE TURN RESPONSE")
    print("="*80)
    
    print(f"\nTranscript: {result.get('transcript', 'N/A')}")
    print(f"\nResponse Text: {result.get('response_text', 'N/A')}")
    print(f"\nAudio Path: {result.get('audio_path', 'N/A')}")
    print(f"\nPlayback Completed: {result.get('playback_completed', 'N/A')}")
    
    # Print timings
    timings = result.get('timings', {})
    if timings:
        print("\n" + "-"*80)
        print("TIMING METRICS (milliseconds)")
        print("-"*80)
        for key, value in sorted(timings.items()):
            if value is not None:
                print(f"  {key:25s}: {value:10.2f} ms")
        print("-"*80)
        
        # Calculate derived metrics
        total = timings.get('total_ms', 0)
        print(f"\nDERIVED METRICS:")
        print(f"  LLM wait time (after STT): {timings.get('llm_ms', 0):.2f} ms")
        print(f"  TTS time: {timings.get('tts_ms', 0):.2f} ms")
        print(f"  Total pipeline time: {total:.2f} ms ({total/1000:.2f} s)")
    
    print("\n" + "="*80 + "\n")
    
except requests.exceptions.RequestException as e:
    print(f"Error: {e}")
except json.JSONDecodeError as e:
    print(f"JSON decode error: {e}")
    print(f"Response text: {resp.text[:500]}")
