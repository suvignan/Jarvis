/**
 * Browser-based audio capture using Web Audio API and MediaRecorder.
 * Captures microphone input and converts to WAV format.
 */

const LOG_TAG = '[AudioCapture]';

interface AudioCaptureOptions {
  durationMs: number;
  onProgress?: (percent: number) => void;
}

interface AudioCaptureResult {
  wavData: Blob;
  base64: string;
}

/**
 * Request and manage microphone access
 */
export async function requestMicrophoneAccess(): Promise<MediaStream> {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        sampleRate: 16000,
        echoCancellation: false,
        noiseSuppression: false,
        autoGainControl: false,
      },
    });
    // Log stream settings for diagnostics
    try {
      const track = stream.getAudioTracks()[0];
      const settings = track.getSettings ? track.getSettings() : {};
      console.log(LOG_TAG, 'Acquired audio track settings:', settings);
    } catch (e) {
      console.log(LOG_TAG, 'Could not read track settings', e);
    }
    console.log(LOG_TAG, 'Microphone access granted');
    return stream;
  } catch (error) {
    if (error instanceof DOMException && error.name === 'NotAllowedError') {
      throw new Error('Microphone permission denied. Please allow microphone access.');
    } else if (error instanceof DOMException && error.name === 'NotFoundError') {
      throw new Error('No microphone device found. Please check your audio hardware.');
    }
    throw new Error(`Microphone access failed: ${error instanceof Error ? error.message : String(error)}`);
  }
}

/**
 * Capture audio from microphone stream for a specified duration
 */
export async function captureAudio(options: AudioCaptureOptions): Promise<AudioCaptureResult> {
  let stream: MediaStream | null = null;
  let mediaRecorder: MediaRecorder | null = null;
  let startTime = 0;
  const chunks: Blob[] = [];

  try {
    // Request microphone access
    stream = await requestMicrophoneAccess();
    startTime = Date.now();

    // Create MediaRecorder
    // Prefer audio/wav if supported, otherwise audio/webm
    const mimeType = getSupportedMimeType();
    if (!mimeType) {
      throw new Error('No supported audio codec found. Please use Chrome, Firefox, or Edge.');
    }

    console.log(LOG_TAG, 'selected mimeType', mimeType);

    // Log device info (label may be empty until permission granted)
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      const audioInputs = devices.filter((d) => d.kind === 'audioinput');
      console.log(LOG_TAG, 'Available audio input devices:', audioInputs);
    } catch (e) {
      console.log(LOG_TAG, 'Could not enumerate devices', e);
    }

    mediaRecorder = new MediaRecorder(stream, { mimeType });
    console.log(LOG_TAG, `Recording started with MIME type: ${mimeType}`);

    // Collect audio data
    mediaRecorder.ondataavailable = (event) => {
      if (event.data.size > 0) {
        chunks.push(event.data);
      }
    };

    // Start recording
    mediaRecorder.start(100); // Collect data every 100ms

    // Wait for specified duration
    await new Promise<void>((resolve) => {
      const startMs = Date.now();

      const updateProgress = () => {
        const elapsed = Date.now() - startMs;
        const percent = Math.min(100, Math.round((elapsed / options.durationMs) * 100));
        options.onProgress?.(percent);

        if (elapsed >= options.durationMs) {
          resolve();
        } else {
          setTimeout(updateProgress, 100);
        }
      };

      updateProgress();
    });

    // Stop recording
    mediaRecorder.stop();
    await new Promise<void>((resolve) => {
      mediaRecorder!.onstop = () => resolve();
    });

    console.log(LOG_TAG, `Recording stopped after ${Date.now() - startTime}ms`);

    // Convert to WAV if needed
    let wavBlob: Blob;
    if (mimeType === 'audio/wav') {
      wavBlob = new Blob(chunks, { type: 'audio/wav' });
    } else {
      // For webm or other formats, we'll need to convert
      wavBlob = await convertToWav(new Blob(chunks, { type: mimeType }));
    }

    // Convert to base64
    const base64 = await blobToBase64(wavBlob);

    return {
      wavData: wavBlob,
      base64: base64.split(',')[1] || base64, // Remove data URL scheme if present
    };
  } finally {
    // Clean up
    if (stream) {
      stream.getTracks().forEach((track) => track.stop());
    }
    mediaRecorder = null;
  }
}

/**
 * Find a supported audio MIME type
 */
function getSupportedMimeType(): string | null {
  const mimeTypes = ['audio/wav', 'audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus'];

  for (const mimeType of mimeTypes) {
    if (MediaRecorder.isTypeSupported(mimeType)) {
      return mimeType;
    }
  }

  return null;
}

/**
 * Convert blob to base64 string
 */
async function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = reader.result as string;
      resolve(result);
    };
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

/**
 * Simple WebM to WAV converter using Web Audio API
 */
async function convertToWav(blob: Blob): Promise<Blob> {
  const arrayBuffer = await blob.arrayBuffer();
  const audioContext = new (window.AudioContext || (window as any).webkitAudioContext)();

  try {
    const audioBuffer = await audioContext.decodeAudioData(arrayBuffer);
    return encodeWAV(audioBuffer);
  } catch {
    // If decoding fails, return original blob
    console.warn(LOG_TAG, 'WAV conversion failed, using original blob');
    return blob;
  }
}

/**
 * Encode AudioBuffer to WAV format
 */
function encodeWAV(audioBuffer: AudioBuffer): Blob {
  const numberOfChannels = audioBuffer.numberOfChannels;
  const sampleRate = audioBuffer.sampleRate;
  const format = 1; // PCM
  const bitDepth = 16;

  const bytesPerSample = bitDepth / 8;
  const blockAlign = numberOfChannels * bytesPerSample;

  const channelData: Float32Array[] = [];
  for (let i = 0; i < numberOfChannels; i++) {
    channelData.push(audioBuffer.getChannelData(i));
  }

  const interleaved = interleaveChannels(channelData);
  const dataLength = interleaved.length * bytesPerSample;
  const buffer = new ArrayBuffer(44 + dataLength);
  const view = new DataView(buffer);

  const writeString = (offset: number, string: string) => {
    for (let i = 0; i < string.length; i++) {
      view.setUint8(offset + i, string.charCodeAt(i));
    }
  };

  writeString(0, 'RIFF');
  view.setUint32(4, 36 + dataLength, true);
  writeString(8, 'WAVE');

  // fmt sub-chunk
  writeString(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, format, true);
  view.setUint16(22, numberOfChannels, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * blockAlign, true);
  view.setUint16(32, blockAlign, true);
  view.setUint16(34, bitDepth, true);

  // data sub-chunk
  writeString(36, 'data');
  view.setUint32(40, dataLength, true);

  let offset = 44;
  for (let i = 0; i < interleaved.length; i++) {
    view.setInt16(offset, interleaved[i] * 0x7fff, true);
    offset += bytesPerSample;
  }

  return new Blob([buffer], { type: 'audio/wav' });
}

/**
 * Interleave multi-channel audio data
 */
function interleaveChannels(channelData: Float32Array[]): Float32Array {
  const length = channelData[0].length * channelData.length;
  const result = new Float32Array(length);
  let index = 0;
  const channelCount = channelData.length;

  for (let i = 0; i < channelData[0].length; i++) {
    for (let channelIndex = 0; channelIndex < channelCount; channelIndex++) {
      result[index++] = channelData[channelIndex][i];
    }
  }

  return result;
}

export { AudioCaptureOptions, AudioCaptureResult };
