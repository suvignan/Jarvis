#!/usr/bin/env python3
"""Test script for browser-based audio capture integration.

This script tests the new audio_data parameter in the voice turn request.
"""

import base64
import asyncio
import json
from pathlib import Path
import httpx


BACKEND_URL = "http://127.0.0.1:8000"
TEST_AUDIO_PATH = Path(__file__).parent / "jarvis" / "frontend" / "public" / "test_audio_440hz.wav"


async def test_voice_turn_with_browser_audio():
    """Test the voice turn with browser-captured audio."""
    
    # Read test audio file
    if not TEST_AUDIO_PATH.exists():
        print(f"[ERROR] Test audio file not found: {TEST_AUDIO_PATH}")
        return
    
    with open(TEST_AUDIO_PATH, 'rb') as f:
        audio_data = f.read()
    
    audio_base64 = base64.b64encode(audio_data).decode('utf-8')
    print(f"[OK] Test audio loaded ({len(audio_data)} bytes, {len(audio_base64)} chars base64)")
    
    # Test the voice turn with audio_data parameter
    async with httpx.AsyncClient(timeout=30.0) as client:
        payload = {
            "capture_seconds": 5,
            "playback": False,
            "language": None,
            "audio_data": audio_base64,
        }
        
        print(f"\n[SEND] Sending test request...")
        print(f"   Request size: {len(json.dumps(payload))} bytes")
        
        try:
            response = await client.post(
                f"{BACKEND_URL}/api/voice/turn",
                json=payload,
            )
            
            print(f"[OK] Response status: {response.status_code}")
            
            if response.status_code == 200:
                result = response.json()
                print(f"\n[OK] Success!")
                print(f"  Transcript: {result.get('transcript', '[empty]')}")
                print(f"  Response: {result.get('response_text', '[empty]')}")
                print(f"  Audio path: {result.get('audio_path', '[None]')}")
                print(f"  Playback completed: {result.get('playback_completed', False)}")
            else:
                print(f"[ERROR] Error response:")
                try:
                    print(json.dumps(response.json(), indent=2))
                except:
                    print(response.text)
        
        except Exception as e:
            print(f"[ERROR] Request failed: {e}")


async def main():
    print("=" * 60)
    print("Browser Audio Capture Integration Test")
    print("=" * 60)
    
    await test_voice_turn_with_browser_audio()
    
    print("\n" + "=" * 60)
    print("Test complete")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
