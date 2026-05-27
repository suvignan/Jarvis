import { getRuntimeBrowserApiBaseUrl, getRuntimeBaseUrl } from './runtimeApi.js';
import { captureAudio } from './audioCapture.js';

export type VoiceTurnRequest = {
	captureSeconds?: number;
	playback?: boolean;
	language?: string | null;
	audioData?: string | null; // Base64-encoded WAV audio from browser capture
};

export type VoiceTurnResponse = {
	transcript: string;
	response_text: string;
	audio_path: string | null;
	playback_completed: boolean;
};

export type VoiceTurnError = Error & {
	status?: number;
	details?: string;
};

export function resolveRuntimeAudioUrl(audioPath: string | null): string | null {
	if (!audioPath) return null;
	if (/^https?:\/\//i.test(audioPath)) {
		return audioPath;
	}

	const normalizedPath = audioPath.replace(/\\/g, '/');
	const fileName = normalizedPath.split('/').pop();
	if (!fileName) return null;

	return `${getRuntimeBaseUrl()}/runtime/audio/output/${encodeURIComponent(fileName)}`;
}

const requestLog = (msg: string) => console.log(`[FETCH] ${msg}`);

export async function requestVoiceTurn(request: VoiceTurnRequest = {}, signal?: AbortSignal): Promise<VoiceTurnResponse> {
	const fetchId = Math.random().toString(36).substring(2, 9);
	requestLog(`[${fetchId}] fetch started`);
	
	// Monitor abort signal
	if (signal) {
		signal.addEventListener('abort', () => {
			requestLog(`[${fetchId}] ABORT_SIGNAL fired`);
		}, { once: true });
	}
	
	try {
		requestLog(`[${fetchId}] calling /voice/turn`);
		const response = await fetch(`${getRuntimeBrowserApiBaseUrl()}/voice/turn`, {
			method: 'POST',
			headers: {
				'Content-Type': 'application/json',
			},
			signal,
			body: JSON.stringify({
				capture_seconds: request.captureSeconds ?? 5,
				playback: request.playback ?? true,
				language: request.language ?? null,
				audio_data: request.audioData ?? null,
			}),
		});
		
		requestLog(`[${fetchId}] fetch returned status=${response.status}`);

		if (!response.ok) {
			requestLog(`[${fetchId}] response not ok, status=${response.status}`);
			let message = `Voice turn failed with ${response.status}`;
			let details: string | undefined;
			try {
				const errorBody = await response.json() as { message?: string; details?: string };
				message = errorBody.message || message;
				details = errorBody.details;
				requestLog(`[${fetchId}] error body: ${JSON.stringify(errorBody)}`);
			} catch {
				requestLog(`[${fetchId}] error body not JSON`);
				// Keep the status-based message when the response body is not JSON.
			}

			const error = new Error(details ? `${message}: ${details}` : message) as VoiceTurnError;
			error.status = response.status;
			error.details = details;
			throw error;
		}

		requestLog(`[${fetchId}] parsing response JSON`);
		const result = await response.json() as VoiceTurnResponse;
		requestLog(`[${fetchId}] fetch completed successfully`);
		return result;
	} catch (err) {
		if (err instanceof Error) {
			if (err.name === 'AbortError') {
				requestLog(`[${fetchId}] AbortError: ${err.message}`);
			} else {
				requestLog(`[${fetchId}] Error: ${err.name}: ${err.message}`);
			}
		} else {
			requestLog(`[${fetchId}] Unknown error: ${String(err)}`);
		}
		throw err;
	}
}

/**
 * Request a voice turn with browser-captured audio.
 * Captures audio from the microphone and sends it to the backend.
 */
export async function requestVoiceTurnWithBrowserAudio(
	request: VoiceTurnRequest = {},
	options: {
		onProgress?: (phase: string, percent: number) => void;
		signal?: AbortSignal;
	} = {},
): Promise<VoiceTurnResponse> {
	const fetchId = Math.random().toString(36).substring(2, 9);
	requestLog(`[${fetchId}] browser audio capture started`);

	try {
		// Phase 1: Request microphone permission and capture audio
		options.onProgress?.('capture', 0);
		const captureSeconds = request.captureSeconds ?? 5;
		const audioResult = await captureAudio({
			durationMs: captureSeconds * 1000,
			onProgress: (percent) => options.onProgress?.('capture', percent),
		});
		requestLog(`[${fetchId}] audio capture complete, size=${audioResult.base64.length}`);
		options.onProgress?.('capture', 100);

		// Phase 2: Send audio to backend
		options.onProgress?.('processing', 0);
		const response = await requestVoiceTurn(
			{
				...request,
				audioData: audioResult.base64,
			},
			options.signal,
		);
		options.onProgress?.('processing', 100);

		return response;
	} catch (err) {
		requestLog(`[${fetchId}] error: ${err instanceof Error ? err.message : String(err)}`);
		throw err;
	}
}