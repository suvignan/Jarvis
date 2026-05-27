import { useEffect, useRef, useState } from 'react';

import { useConnect, useDisconnect, useRefreshHealth, useClearConversation } from '../hooks/useRuntimeActions.js';
import { DiagnosticsPanel } from './DiagnosticsPanel.js';
import { RuntimeIndicator } from './RuntimeIndicator.js';
import { TranscriptTimeline } from './TranscriptTimeline.js';
import type { RuntimeState } from '../runtime/runtimeTypes.js';
import type { RuntimeStore } from '../state/useRuntimeStore.js';
import { useRuntimeStore } from '../state/useRuntimeStore.js';
import { requestVoiceTurnWithBrowserAudio, resolveRuntimeAudioUrl } from '../services/voiceApi.js';

const stateDescriptions: Record<RuntimeState, string> = {
	idle: 'Ready to listen for the next turn.',
	listening: 'Microphone capture is active.',
	transcribing: 'Backend is stabilizing speech into text.',
	thinking: 'Assistant is reasoning locally.',
	responding: 'Assistant tokens are arriving.',
	speaking: 'TTS playback is underway.',
	interrupted: 'User interruption is in effect.',
	reconnecting: 'Restoring runtime connectivity.',
	disconnected: 'Runtime connection is offline.',
};

export function ConversationShell() {
	const runtimeState = useRuntimeStore((state: RuntimeStore) => state.runtimeState);
	const connectionState = useRuntimeStore((state: RuntimeStore) => state.connectionState);
	const lastEventLabel = useRuntimeStore((state: RuntimeStore) => state.lastEventLabel);
	const errorMessage = useRuntimeStore((state: RuntimeStore) => state.errorMessage);
	const [isStartingTurn, setIsStartingTurn] = useState(false);
	const [voiceSessionBanner, setVoiceSessionBanner] = useState<string | null>(null);
	const activeAbortControllerRef = useRef<AbortController | null>(null);
	const activeAudioRef = useRef<HTMLAudioElement | null>(null);
	const activeTurnIdRef = useRef(0);
	const suppressPlaybackRef = useRef(false);
	
	// Use stable action hooks (not inline selectors) so effect deps stay stable
	const connect = useConnect();
	const disconnect = useDisconnect();
	const refreshHealth = useRefreshHealth();
	const clearConversation = useClearConversation();

	// This effect now runs only ONCE on mount because connect, disconnect, refreshHealth
	// have stable identity (thanks to useRuntimeActions hooks)
	useEffect(() => {
		connect();
		void refreshHealth();
		return () => {
			activeAbortControllerRef.current?.abort();
			activeAbortControllerRef.current = null;
			if (activeAudioRef.current) {
				activeAudioRef.current.pause();
				activeAudioRef.current.currentTime = 0;
				activeAudioRef.current = null;
			}
			disconnect();
		};
	}, []); // Empty deps: truly one-time effect

	const stopActivePlayback = () => {
		if (!activeAudioRef.current) {
			return;
		}

		console.log('[TURN] playback interrupted');
		activeAudioRef.current.pause();
		activeAudioRef.current.currentTime = 0;
		activeAudioRef.current = null;
	};

	const abortActiveTurn = () => {
		if (activeAbortControllerRef.current) {
			console.log('[TURN] fetch aborted');
			activeAbortControllerRef.current.abort();
			activeAbortControllerRef.current = null;
		}
		stopActivePlayback();
	};

	const handleStop = () => {
		// Soft stop: do not abort the fetch, so the assistant can still finish the turn
		// and return text. This only suppresses/interrupts playback.
		suppressPlaybackRef.current = true;
		stopActivePlayback();
		setVoiceSessionBanner('Stopping playback. Reply will continue as text.');
	};

	const handleSpeak = async () => {
		console.log('[TURN_LIFECYCLE] handleSpeak called');
		abortActiveTurn();
		const turnController = new AbortController();
		activeAbortControllerRef.current = turnController;
		const turnId = ++activeTurnIdRef.current;
		suppressPlaybackRef.current = false;
		console.log('[TURN] start new', turnId);
		setIsStartingTurn(true);
		try {
			console.log('[TURN_LIFECYCLE] capturing browser audio', { turnId });
			setVoiceSessionBanner('Requesting microphone access...');
			
			const turn = await requestVoiceTurnWithBrowserAudio(
				{ playback: false },
				{
					signal: turnController.signal,
					onProgress: (phase, percent) => {
						if (phase === 'capture') {
							setVoiceSessionBanner(`Listening. Speak now... (${percent}%)`);
						} else if (phase === 'processing') {
							setVoiceSessionBanner('Processing your speech...');
						}
					},
				},
			);
			console.log('[TURN_LIFECYCLE] requestVoiceTurnWithBrowserAudio returned', { turnId });
			
			if (turnController.signal.aborted || activeTurnIdRef.current !== turnId) {
				console.log('[TURN] stale response rejected', { turnId, currentTurnId: activeTurnIdRef.current, aborted: turnController.signal.aborted });
				return;
			}
			
			const audioUrl = resolveRuntimeAudioUrl(turn.audio_path);
			console.log('[TURN_LIFECYCLE] audio URL resolved', { turnId, hasAudioUrl: !!audioUrl });

			if (audioUrl && !suppressPlaybackRef.current) {
				console.log('[TURN_LIFECYCLE] fetching audio', { turnId, audioUrl });
				const audioFetch = await fetch(audioUrl, { cache: 'no-store' });
				if (!audioFetch.ok) {
					throw new Error(`Audio fetch failed with ${audioFetch.status}`);
				}
				if (turnController.signal.aborted || activeTurnIdRef.current !== turnId) {
					console.log('[TURN] stale response rejected', { turnId, reason: 'audio fetch aborted' });
					return;
				}

				console.log('[TURN_LIFECYCLE] creating audio element', { turnId });
				const audio = new Audio(audioUrl);
				audio.preload = 'auto';
				activeAudioRef.current = audio;
				
				console.log('[TURN_LIFECYCLE] calling audio.play()', { turnId });
				await audio.play();
				console.log('[TURN_LIFECYCLE] audio.play() returned', { turnId });
				
				if (turnController.signal.aborted || activeTurnIdRef.current !== turnId) {
					console.log('[TURN_LIFECYCLE] abort before playback, stopping audio', { turnId });
					stopActivePlayback();
					return;
				}
				
				console.log('[TURN_LIFECYCLE] waiting for audio end', { turnId });
				await new Promise<void>((resolve, reject) => {
					audio.addEventListener('ended', () => {
						console.log('[TURN_LIFECYCLE] audio ended event', { turnId });
						if (activeTurnIdRef.current === turnId) {
							activeAudioRef.current = null;
						}
						resolve();
					}, { once: true });
					audio.addEventListener('error', () => {
						console.log('[TURN_LIFECYCLE] audio error event', { turnId });
						reject(new Error('Audio playback failed'));
					}, { once: true });
				});
				console.log('[TURN_LIFECYCLE] audio playback complete', { turnId });
			}

			if (audioUrl && suppressPlaybackRef.current) {
				console.log('[TURN_LIFECYCLE] playback suppressed by user stop', { turnId });
			}

			if (turn.response_text) {
				setVoiceSessionBanner(turn.response_text);
			} else {
				setVoiceSessionBanner('Microphone capture completed.');
			}
			console.log('[TURN_LIFECYCLE] turn succeeded', { turnId });
		} catch (error) {
			if (turnController.signal.aborted || (error instanceof DOMException && error.name === 'AbortError')) {
				console.log('[TURN] fetch aborted', { turnId, errorName: error instanceof DOMException ? error.name : 'unknown' });
				setVoiceSessionBanner('Previous turn aborted.');
				return;
			}
			console.error('[TURN_LIFECYCLE] turn error', { turnId, error });
			const errorMessage = error instanceof Error ? error.message : 'Microphone turn failed. Check browser permissions and backend health.';
			setVoiceSessionBanner(errorMessage);
		} finally {
			console.log('[TURN_LIFECYCLE] finally block', { turnId });
			if (activeAbortControllerRef.current === turnController) {
				activeAbortControllerRef.current = null;
			}
			if (activeTurnIdRef.current === turnId) {
				setIsStartingTurn(false);
			}
		}
	};

	const runtimeBanner = voiceSessionBanner
		?? (runtimeState === 'speaking'
		? 'Assistant is speaking now.'
		: runtimeState === 'listening'
			? 'Microphone capture is active. Speak into the mic now.'
			: runtimeState === 'responding'
				? 'Assistant is generating a response.'
				: runtimeState === 'thinking'
					? 'Backend is thinking.'
					: null);

	const runtimeBannerTone = voiceSessionBanner
		? 'border border-white/10 bg-white/5 text-slate-200'
		: runtimeState === 'speaking'
			? 'border border-rose-300/20 bg-rose-400/10 text-rose-100'
			: runtimeState === 'listening'
				? 'border border-cyan-300/20 bg-cyan-400/10 text-cyan-100'
				: 'border border-white/10 bg-white/5 text-slate-200';

	return (
		<div className="min-h-screen bg-ink-950 text-slate-50">
			<div className="absolute inset-0 bg-[radial-gradient(circle_at_top,_rgba(99,215,255,0.12),_transparent_45%),radial-gradient(circle_at_bottom_right,_rgba(110,243,214,0.10),_transparent_28%)]" />
			<div className="absolute inset-0 bg-runtime-grid bg-[size:72px_72px] opacity-20" />

			<div className="relative mx-auto flex min-h-screen max-w-7xl flex-col gap-6 px-4 py-5 sm:px-6 lg:px-8">
				<header className="flex flex-col gap-4 rounded-3xl border border-white/10 bg-white/5 px-5 py-4 shadow-runtime backdrop-blur-xl lg:flex-row lg:items-center lg:justify-between">
					<div>
						<p className="text-[11px] uppercase tracking-[0.34em] text-slate-400">Jarvis Desktop Runtime V2</p>
						<h1 className="mt-2 text-2xl font-semibold tracking-tight text-white">Realtime conversational surface</h1>
						<p className="mt-1 max-w-2xl text-sm leading-6 text-slate-400">
							Frontend mirrors backend runtime state. It does not own orchestration, audio capture, stabilization, or model lifecycle.
						</p>
					</div>

					<div className="flex flex-wrap items-center gap-3">
						<RuntimeIndicator state={runtimeState} />
						<div className="rounded-full border border-white/10 bg-black/20 px-3 py-1 text-xs text-slate-300">{connectionState}</div>
						<button
							type="button"
							onClick={() => void handleSpeak()}
							disabled={isStartingTurn}
							className="rounded-full bg-glow-aqua/90 px-4 py-2 text-sm font-medium text-ink-950 transition hover:bg-glow-aqua disabled:cursor-not-allowed disabled:opacity-60"
						>
							{isStartingTurn ? 'Listening...' : 'Speak'}
						</button>
						{isStartingTurn ? (
							<button
								type="button"
								onClick={handleStop}
								className="rounded-full border border-rose-300/30 bg-rose-400/15 px-4 py-2 text-sm font-medium text-rose-100 transition hover:border-rose-300/50 hover:bg-rose-400/25"
							>
								Stop
							</button>
						) : null}
						<button
							type="button"
							onClick={() => void refreshHealth()}
							className="rounded-full border border-white/10 bg-white/8 px-4 py-2 text-sm text-slate-100 transition hover:border-white/20 hover:bg-white/12"
						>
							Refresh health
						</button>
						<button
							type="button"
							onClick={clearConversation}
							className="rounded-full border border-white/10 bg-black/20 px-4 py-2 text-sm text-slate-200 transition hover:border-white/20 hover:bg-black/30"
						>
							Clear timeline
						</button>
						{connectionState !== 'connected' ? (
							<button
								type="button"
								onClick={connect}
								className="rounded-full bg-glow-aqua/90 px-4 py-2 text-sm font-medium text-ink-950 transition hover:bg-glow-aqua"
							>
								Reconnect
							</button>
						) : (
							<button
								type="button"
								onClick={disconnect}
								className="rounded-full bg-glow-amber/90 px-4 py-2 text-sm font-medium text-ink-950 transition hover:bg-glow-amber"
							>
								Disconnect
							</button>
						)}
					</div>
				</header>

				<main className="grid flex-1 gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
					<section className="flex min-h-0 flex-col rounded-3xl border border-white/10 bg-black/20 p-5 shadow-runtime backdrop-blur-xl">
						<div className="flex items-center justify-between gap-4 border-b border-white/8 pb-4">
							<div>
								<p className="text-[11px] uppercase tracking-[0.34em] text-slate-500">Conversation</p>
								<p className="mt-1 text-lg text-slate-100">{stateDescriptions[runtimeState]}</p>
							</div>
							<div className="text-right text-xs text-slate-500">
								<p>Realtime UI</p>
								<p>Low-latency streaming</p>
							</div>
						</div>

						{runtimeBanner ? (
							<div className={`mt-4 rounded-2xl px-4 py-3 text-sm ${runtimeBannerTone}`}>
								{runtimeBanner}
							</div>
						) : null}

						{runtimeState === 'interrupted' ? (
							<div className="rounded-2xl border border-amber-300/20 bg-amber-400/10 px-4 py-3 text-sm text-amber-100">
								Interruption propagated from the backend. The frontend is holding the latest stable transcript and waiting for the next runtime event.
								<span className="ml-2 text-xs uppercase tracking-[0.24em] text-amber-200/70">{lastEventLabel}</span>
							</div>
						) : null}

						{connectionState === 'reconnecting' ? (
							<div className="rounded-2xl border border-cyan-300/20 bg-cyan-400/10 px-4 py-3 text-sm text-cyan-100">
								WebSocket is reconnecting. Runtime state remains visible and will resync automatically when the backend comes back.
							</div>
						) : null}

						<div className="mt-5 min-h-0 flex-1 overflow-y-auto pr-1">
							<TranscriptTimeline />
						</div>

						{errorMessage ? (
							<div className="mt-4 rounded-2xl border border-rose-300/20 bg-rose-400/10 px-4 py-3 text-sm text-rose-100">
								{errorMessage}
							</div>
						) : null}
					</section>

					<div className="flex flex-col gap-6">
						<section className="rounded-3xl border border-white/10 bg-white/5 p-5 shadow-runtime backdrop-blur-xl">
							<p className="text-[11px] uppercase tracking-[0.34em] text-slate-500">Runtime pulse</p>
							<div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-1">
								<div className="rounded-2xl border border-white/8 bg-black/20 px-4 py-3">
									<p className="text-xs uppercase tracking-[0.25em] text-slate-500">Visibility</p>
									<p className="mt-1 text-sm text-slate-100">Live state mirrors backend events, not local guesses.</p>
								</div>
								<div className="rounded-2xl border border-white/8 bg-black/20 px-4 py-3">
									<p className="text-xs uppercase tracking-[0.25em] text-slate-500">Perceived latency</p>
									<p className="mt-1 text-sm text-slate-100">Partial transcript and token streams render immediately.</p>
								</div>
							</div>
						</section>

						<DiagnosticsPanel />
					</div>
				</main>
			</div>
		</div>
	);
}