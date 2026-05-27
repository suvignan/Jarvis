"""Create a minimal valid PCM16 WAV file for testing.

This generates a 1-second silence WAV file to test the pipeline.
"""

import struct
import wave

def create_test_wav(output_path, duration_sec=1.0, sample_rate=16000, channels=1):
    """Create a silence WAV file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Create silence (zero samples)
    num_samples = int(duration_sec * sample_rate)
    audio_data = struct.pack('<' + 'h' * (num_samples * channels), 
                             *[0] * (num_samples * channels))
    
    with wave.open(str(output_path), 'wb') as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(2)  # 16-bit = 2 bytes
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(audio_data)
    
    print(f"✓ Created test WAV: {output_path}")
    print(f"  Duration: {duration_sec}s")
    print(f"  Sample Rate: {sample_rate} Hz")
    print(f"  Channels: {channels}")
    print(f"  Size: {output_path.stat().st_size} bytes")
    return output_path


if __name__ == "__main__":
    from pathlib import Path
    test_wav = Path("c:/Users/srisu/OneDrive/Desktop/Jarvis/test_silence_1sec.wav")
    create_test_wav(test_wav, duration_sec=1.0)
