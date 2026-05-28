import React, { useEffect, useRef, useState } from 'react';

import { useConnect, useDisconnect, useRefreshHealth } from '../hooks/useRuntimeActions.js';
import type { RuntimeState } from '../runtime/runtimeTypes.js';
import type { RuntimeStore } from '../state/useRuntimeStore.js';
import { useRuntimeStore } from '../state/useRuntimeStore.js';
import { requestVoiceTurnWithBrowserAudio, resolveRuntimeAudioUrl } from '../services/voiceApi.js';
import { RuntimeIndicator } from './RuntimeIndicator.js';
import { DiagnosticsFullScreen } from './DiagnosticsFullScreen.js';

type WorkspaceView = 'assistant' | 'diagnostics';

const runtimeDescriptions: Record<RuntimeState, string> = {
	idle: 'Ready',
	listening: 'Listening',
	transcribing: 'Listening',
	thinking: 'Thinking',
	responding: 'Responding',
	speaking: 'Playing audio',
	interrupted: 'Error',
	reconnecting: 'Disconnected',
	disconnected: 'Disconnected',
};

const statusPillTone: Record<RuntimeState, string> = {
	idle: 'border-white/10 bg-white/5 text-slate-200',
	listening: 'border-cyan-300/20 bg-cyan-400/10 text-cyan-100',
	transcribing: 'border-cyan-300/20 bg-cyan-400/10 text-cyan-100',
	thinking: 'border-indigo-300/20 bg-indigo-400/10 text-indigo-100',
	responding: 'border-emerald-300/20 bg-emerald-400/10 text-emerald-100',
	speaking: 'border-rose-300/20 bg-rose-400/10 text-rose-100',
	interrupted: 'border-amber-300/20 bg-amber-400/10 text-amber-100',
	reconnecting: 'border-slate-300/20 bg-slate-400/10 text-slate-100',
	disconnected: 'border-slate-300/20 bg-slate-400/10 text-slate-100',
};

function setHashView(view: WorkspaceView) {
	window.location.hash = view === 'assistant' ? '#assistant' : '#diagnostics';
}

function useWorkspaceView() {
	const [view, setView] = useState<WorkspaceView>(() => (window.location.hash === '#diagnostics' ? 'diagnostics' : 'assistant'));

	useEffect(() => {
		const handleHashChange = () => setView(window.location.hash === '#diagnostics' ? 'diagnostics' : 'assistant');
		window.addEventListener('hashchange', handleHashChange);
		handleHashChange();
		return () => window.removeEventListener('hashchange', handleHashChange);
	}, []);

	return view;
}

function AssistantOrb({ runtimeState }: { runtimeState: RuntimeState }) {
	const getOrbAnimationClass = () => {
		switch (runtimeState) {
			case 'listening':
				return 'animate-pulse';
			case 'thinking':
				return 'animate-pulse';
			case 'speaking':
				return 'animate-pulse';
			default:
				return '';
		}
	};

	const getOrbGlowColor = () => {
		switch (runtimeState) {
			case 'listening':
				return 'bg-cyan-400/20';
			case 'thinking':
				return 'bg-indigo-400/16';
			case 'speaking':
				return 'bg-rose-400/16';
			case 'disconnected':
			case 'reconnecting':
				return 'bg-slate-400/12';
			default:
				return 'bg-cyan-400/10';
		}
	};

	const getOrbGradient = () => {
		switch (runtimeState) {
			case 'listening':
				return 'bg-[radial-gradient(circle_at_35%_35%,rgba(0,240,255,0.32),rgba(18,18,18,0.96)_70%)]';
			case 'thinking':
				return 'bg-[radial-gradient(circle_at_35%_35%,rgba(99,102,241,0.28),rgba(18,18,18,0.96)_70%)]';
			case 'speaking':
				return 'bg-[radial-gradient(circle_at_35%_35%,rgba(244,63,94,0.24),rgba(18,18,18,0.96)_70%)]';
			default:
				return 'bg-[radial-gradient(circle_at_35%_35%,rgba(0,200,240,0.20),rgba(18,18,18,0.96)_72%)]';
		}
	};

	const getShadowColor = () => {
		switch (runtimeState) {
			case 'listening':
				return 'shadow-[0_0_80px_rgba(0,240,255,0.16),0_0_40px_rgba(0,240,255,0.10)]';
			case 'thinking':
				return 'shadow-[0_0_80px_rgba(99,102,241,0.12),0_0_40px_rgba(99,102,241,0.08)]';
			case 'speaking':
				return 'shadow-[0_0_80px_rgba(244,63,94,0.12),0_0_40px_rgba(244,63,94,0.08)]';
			default:
				return 'shadow-[0_0_60px_rgba(0,200,240,0.08),0_0_30px_rgba(0,200,240,0.04)]';
		}
	};

	return (
		<div className="relative flex items-center justify-center">
			{/* Outer glow rings */}
			<div className={`absolute -inset-10 rounded-full blur-2xl opacity-50 transition-all duration-500 ${getOrbGlowColor()}`} />
			<div className={`absolute -inset-6 rounded-full blur-3xl opacity-60 transition-all duration-500 ${getOrbGlowColor()}`} />

			{/* Main orb */}
			<div
				className={`relative z-10 flex h-56 w-56 items-center justify-center rounded-full ${getOrbGradient()} transition-all duration-300 ${getShadowColor()} ${getOrbAnimationClass()}`}
			>
				{/* Inner radiance */}
				<div className="absolute inset-0 rounded-full opacity-40 bg-[radial-gradient(circle_at_40%_40%,rgba(255,255,255,0.1),transparent_60%)]" />

				{/* Icon */}
				<span className="material-symbols-outlined relative z-20 text-[80px] text-cyan-100 opacity-95 drop-shadow-[0_0_20px_rgba(0,240,255,0.3)]">
					mic
				</span>
			</div>
		</div>
	);
}

export function AssistantScreen({
	runtimeState,
	connectionState,
	errorMessage,
	isStartingTurn,
	onSpeak,
	onStop,
	onDisconnect,
	onConnect,
	view,
}: {
	runtimeState: RuntimeState;
	connectionState: RuntimeStore['connectionState'];
	errorMessage: string | null;
	isStartingTurn: boolean;
	onSpeak: () => void;
	onStop: () => void;
	onDisconnect: () => void;
	onConnect: () => void;
	view: WorkspaceView;
}) {
	const lastUpdatedAt = useRuntimeStore((s) => s.lastUpdatedAt);
	const latencyMs = lastUpdatedAt ? Math.max(0, Date.now() - lastUpdatedAt) : null;

	return (
		<main className="min-h-screen overflow-hidden bg-[#070708] text-[#e5e2e1] flex flex-col">
			{/* Atmospheric background layers */}
			<div className="absolute inset-0 z-0">
				{/* Primary gradient backdrop */}
				<div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_50%,rgba(0,200,240,0.05),transparent_40%),linear-gradient(to_bottom,#050506_0%,#0f0f10_50%,#0a0a0b_100%)]" />

				{/* Subtle waveform/landscape texture */}
				<svg className="absolute inset-0 opacity-20" preserveAspectRatio="none" viewBox="0 0 1000 1000">
					<defs>
						<linearGradient id="waveGrad" x1="0%" y1="0%" x2="0%" y2="100%">
							<stop offset="0%" stopColor="rgba(0,200,240,0.1)" />
							<stop offset="100%" stopColor="rgba(0,200,240,0.02)" />
						</linearGradient>
					</defs>
					<path
						d="M0,600 Q250,550 500,600 T1000,600 L1000,1000 L0,1000 Z"
						fill="url(#waveGrad)"
					/>
					<path
						d="M0,700 Q250,650 500,700 T1000,700 L1000,1000 L0,1000 Z"
						fill="rgba(0,200,240,0.02)"
					/>
				</svg>

				{/* Ambient glow depth */}
				<div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_0%,rgba(0,240,255,0.03),transparent_50%)]" />
			</div>

			{/* Header */}
			<header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-white/6 px-6 bg-black/40 backdrop-blur-md">
				<div>
					<h1 className="text-[20px] font-extrabold tracking-tight text-transparent bg-clip-text bg-gradient-to-r from-[#60E6FF] to-[#A1FFCB]">
						JARVIS V2
					</h1>
				</div>

				<div className="flex items-center gap-3 text-slate-300">
					<span className={`rounded-full border px-2 py-1 text-[11px] font-medium transition-all ${statusPillTone[runtimeState]}`}>
						{runtimeDescriptions[runtimeState]}
					</span>
					<span className="text-xs text-slate-500 font-mono">{latencyMs !== null ? `${latencyMs}ms` : '—'}</span>
					<button
						type="button"
						onClick={() => setHashView('diagnostics')}
						className="rounded-full border border-white/6 bg-white/3 px-3 py-1 text-[11px] text-slate-200 transition hover:border-cyan-200/30 hover:bg-cyan-400/8"
					>
						Diagnostics
					</button>
				</div>
			</header>

			{/* Main content area */}
			<section className="relative flex-1 flex flex-col items-center justify-center px-6 py-12 z-10">
				<div className="relative flex flex-col items-center justify-center gap-8 max-w-2xl">
					{/* Orb centerpiece */}
					<div>
						<AssistantOrb runtimeState={runtimeState} />
					</div>

					{/* Status text section */}
					<div className="text-center space-y-2">
						<h2 className="text-2xl font-bold tracking-tight text-slate-50">
							{runtimeDescriptions[runtimeState]}
						</h2>
						<p className="text-sm text-slate-400 leading-relaxed">
							{runtimeState === 'idle'
								? 'Listening when you ready'
								: runtimeState === 'listening'
									? 'Listening for your voice…'
									: runtimeState === 'thinking'
										? 'Processing your input…'
										: runtimeState === 'speaking'
											? 'Playing response…'
											: runtimeState === 'disconnected'
												? 'Connection lost. Reconnecting…'
												: ''}
						</p>
					</div>

					{/* Control buttons */}
					<div className="mt-8 flex items-center gap-4 flex-wrap justify-center">
						<button
							type="button"
							onClick={() => void onSpeak()}
							disabled={isStartingTurn || connectionState === 'disconnected'}
							className="rounded-full px-6 py-2.5 bg-gradient-to-r from-cyan-500/20 to-cyan-400/10 border border-cyan-300/30 text-cyan-50 font-medium text-sm shadow-[0_10px_40px_rgba(0,240,255,0.12),inset_0_1px_0_rgba(255,255,255,0.1)] transition-all duration-200 hover:scale-105 hover:shadow-[0_15px_50px_rgba(0,240,255,0.18)] active:scale-95 disabled:opacity-50 disabled:cursor-not-allowed"
						>
							{isStartingTurn ? 'Listening…' : 'Start Conversation'}
						</button>

						<button
							type="button"
							onClick={onStop}
							className="rounded-full px-6 py-2.5 bg-rose-500/10 border border-rose-300/20 text-rose-200 font-medium text-sm shadow-[0_10px_40px_rgba(244,63,94,0.06)] transition-all duration-200 hover:scale-105 hover:bg-rose-500/15 active:scale-95"
						>
							Stop Speech
						</button>

						<button
							type="button"
							onClick={onDisconnect}
							className="rounded-full px-6 py-2.5 bg-white/5 border border-white/15 text-slate-200 font-medium text-sm shadow-[0_10px_40px_rgba(255,255,255,0.04)] transition-all duration-200 hover:scale-105 hover:border-white/25 hover:bg-white/8 active:scale-95"
						>
							Disconnect
						</button>
					</div>
				</div>
			</section>
		</main>
	);
}

export function JarvisWorkspace() {
	const view = useWorkspaceView();
	const runtimeState = useRuntimeStore((state: RuntimeStore) => state.runtimeState);
	const connectionState = useRuntimeStore((state: RuntimeStore) => state.connectionState);
	const backendHealth = useRuntimeStore((state: RuntimeStore) => state.backendHealth);
	const backendHealthMessage = useRuntimeStore((state: RuntimeStore) => state.backendHealthMessage);
	const errorMessage = useRuntimeStore((state: RuntimeStore) => state.errorMessage);
	const diagnostics = useRuntimeStore((state: RuntimeStore) => state.diagnostics);
	const websocketUrl = useRuntimeStore((state: RuntimeStore) => state.websocketUrl);
	const connect = useConnect();
	const disconnect = useDisconnect();
	const refreshHealth = useRefreshHealth();
	const [isStartingTurn, setIsStartingTurn] = useState(false);
	const [voiceBanner, setVoiceBanner] = useState<string | null>(null);
	const activeAbortControllerRef = useRef<AbortController | null>(null);
	const activeAudioRef = useRef<HTMLAudioElement | null>(null);
	const activeTurnIdRef = useRef(0);
	const suppressPlaybackRef = useRef(false);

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
	}, [connect, disconnect, refreshHealth]);

	const stopActivePlayback = () => {
		if (!activeAudioRef.current) return;
		activeAudioRef.current.pause();
		activeAudioRef.current.currentTime = 0;
		activeAudioRef.current = null;
	};

	const abortActiveTurn = () => {
		if (activeAbortControllerRef.current) {
			activeAbortControllerRef.current.abort();
			activeAbortControllerRef.current = null;
		}
		stopActivePlayback();
	};

	const handleStop = () => {
		suppressPlaybackRef.current = true;
		stopActivePlayback();
		setVoiceBanner('Stopping playback. Reply will continue as text.');
	};

	const handleSpeak = async () => {
		abortActiveTurn();
		const turnController = new AbortController();
		activeAbortControllerRef.current = turnController;
		const turnId = ++activeTurnIdRef.current;
		suppressPlaybackRef.current = false;
		setIsStartingTurn(true);

		try {
			setVoiceBanner('Requesting microphone access...');
			const turn = await requestVoiceTurnWithBrowserAudio(
				{ playback: false, captureSeconds: 5 },
				{
					signal: turnController.signal,
					onProgress: (phase, percent) => {
						if (phase === 'capture') {
							setVoiceBanner(`Listening. Speak now... (${percent}%)`);
						} else if (phase === 'processing') {
							setVoiceBanner('Processing your speech...');
						}
					},
				},
			);

			if (turnController.signal.aborted || activeTurnIdRef.current !== turnId) {
				return;
			}

			const audioUrl = resolveRuntimeAudioUrl(turn.audio_path);
			if (audioUrl && !suppressPlaybackRef.current) {
				const audioFetch = await fetch(audioUrl, { cache: 'no-store' });
				if (!audioFetch.ok) {
					throw new Error(`Audio fetch failed with ${audioFetch.status}`);
				}
				if (turnController.signal.aborted || activeTurnIdRef.current !== turnId) {
					return;
				}

				const audio = new Audio(audioUrl);
				audio.preload = 'auto';
				activeAudioRef.current = audio;
				await audio.play();

				await new Promise<void>((resolve, reject) => {
					audio.addEventListener('ended', () => {
						if (activeTurnIdRef.current === turnId) {
							activeAudioRef.current = null;
						}
						resolve();
					}, { once: true });
					audio.addEventListener('error', () => reject(new Error('Audio playback failed')), { once: true });
				});
			}

			setVoiceBanner(turn.response_text || turn.transcript || 'Microphone capture completed.');
		} catch (error) {
			if (turnController.signal.aborted || (error instanceof DOMException && error.name === 'AbortError')) {
				setVoiceBanner('Previous turn aborted.');
				return;
			}
			setVoiceBanner(error instanceof Error ? error.message : 'Microphone turn failed.');
		} finally {
			if (activeAbortControllerRef.current === turnController) {
				activeAbortControllerRef.current = null;
			}
			if (activeTurnIdRef.current === turnId) {
				setIsStartingTurn(false);
			}
		}
	};

	if (view === 'diagnostics') {
		return (
			<DiagnosticsFullScreen
				runtimeState={runtimeState}
				connectionState={connectionState}
				backendHealth={backendHealth}
				backendHealthMessage={backendHealthMessage}
				backendUrl={useRuntimeStore.getState().backendUrl}
				websocketUrl={websocketUrl}
				diagnostics={diagnostics}
				lastUpdatedAt={useRuntimeStore.getState().lastUpdatedAt}
				errorMessage={errorMessage}
				onAssistant={() => setHashView('assistant')}
			/>
		);
	}

	return (
		<AssistantScreen
			runtimeState={runtimeState}
			connectionState={connectionState}
			errorMessage={errorMessage}
			isStartingTurn={isStartingTurn}
			onSpeak={() => void handleSpeak()}
			onStop={handleStop}
			onDisconnect={disconnect}
			onConnect={connect}
			view={view}
		/>
	);
}
