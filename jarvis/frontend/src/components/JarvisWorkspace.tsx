import React, { useEffect, useRef, useState } from 'react';

import { useConnect, useDisconnect, useRefreshHealth } from '../hooks/useRuntimeActions.js';
import type { RuntimeState } from '../runtime/runtimeTypes.js';
import type { RuntimeStore } from '../state/useRuntimeStore.js';
import { useRuntimeStore } from '../state/useRuntimeStore.js';
import { requestVoiceTurnWithBrowserAudio, resolveRuntimeAudioUrl } from '../services/voiceApi.js';
import { RuntimeIndicator } from './RuntimeIndicator.js';
import { DiagnosticsFullScreen } from './DiagnosticsFullScreen.js';
import { SystemCoreSidebar } from './SystemCoreSidebar.js';

type WorkspaceView = 'assistant' | 'diagnostics' | 'backend' | 'settings' | 'logs';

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
	idle: 'border-cyan-400/20 bg-cyan-400/8 text-cyan-100',
	listening: 'border-cyan-300/40 bg-cyan-400/15 text-cyan-50',
	transcribing: 'border-cyan-300/40 bg-cyan-400/15 text-cyan-50',
	thinking: 'border-indigo-300/30 bg-indigo-400/12 text-indigo-100',
	responding: 'border-emerald-300/30 bg-emerald-400/12 text-emerald-100',
	speaking: 'border-rose-300/30 bg-rose-400/12 text-rose-100',
	interrupted: 'border-amber-300/30 bg-amber-400/12 text-amber-100',
	reconnecting: 'border-slate-300/20 bg-slate-400/8 text-slate-100',
	disconnected: 'border-slate-300/20 bg-slate-400/8 text-slate-100',
};

function setHashView(view: WorkspaceView) {
	window.location.hash = view === 'assistant' ? '#assistant' : `#${view}`;
}

function useWorkspaceView() {
	const [view, setView] = useState<WorkspaceView>(() => {
		const hash = window.location.hash.slice(1);
		return (hash as WorkspaceView) || 'assistant';
	});

	useEffect(() => {
		const handleHashChange = () => {
			const hash = window.location.hash.slice(1);
			setView((hash as WorkspaceView) || 'assistant');
		};
		window.addEventListener('hashchange', handleHashChange);
		return () => window.removeEventListener('hashchange', handleHashChange);
	}, []);

	return view;
}

function AssistantOrb({ runtimeState }: { runtimeState: RuntimeState }) {
	const [isAnimating, setIsAnimating] = useState(false);

	const getOrbStateColor = (): { glow: string; gradient: string; shadow: string } => {
		switch (runtimeState) {
			case 'listening':
				return {
					glow: 'bg-cyan-400/25',
					gradient: 'bg-[radial-gradient(circle_at_30%_30%,rgba(0,240,255,0.4),rgba(10,20,40,0.96)_65%)]',
					shadow: 'shadow-[0_0_100px_rgba(0,240,255,0.25),0_0_50px_rgba(0,240,255,0.15),inset_0_0_60px_rgba(0,240,255,0.1)]',
				};
			case 'thinking':
				return {
					glow: 'bg-indigo-500/20',
					gradient: 'bg-[radial-gradient(circle_at_30%_30%,rgba(99,102,241,0.35),rgba(10,20,40,0.96)_65%)]',
					shadow: 'shadow-[0_0_100px_rgba(99,102,241,0.20),0_0_50px_rgba(99,102,241,0.12),inset_0_0_60px_rgba(99,102,241,0.08)]',
				};
			case 'speaking':
				return {
					glow: 'bg-rose-400/20',
					gradient: 'bg-[radial-gradient(circle_at_30%_30%,rgba(244,63,94,0.32),rgba(10,20,40,0.96)_65%)]',
					shadow: 'shadow-[0_0_100px_rgba(244,63,94,0.18),0_0_50px_rgba(244,63,94,0.10),inset_0_0_60px_rgba(244,63,94,0.08)]',
				};
			default:
				return {
					glow: 'bg-cyan-400/12',
					gradient: 'bg-[radial-gradient(circle_at_30%_30%,rgba(0,200,240,0.25),rgba(10,20,40,0.96)_65%)]',
					shadow: 'shadow-[0_0_80px_rgba(0,200,240,0.12),0_0_40px_rgba(0,200,240,0.08),inset_0_0_50px_rgba(0,200,240,0.06)]',
				};
		}
	};

	const state = getOrbStateColor();
	const shouldPulse = ['listening', 'thinking', 'speaking'].includes(runtimeState);

	return (
		<div className="relative flex items-center justify-center py-12">
			{/* Outer atmosphere glow (largest) */}
			<div
				className={`absolute -inset-20 rounded-full blur-3xl opacity-40 transition-all duration-700 ${state.glow} ${
					shouldPulse ? 'animate-pulse-soft' : ''
				}`}
			/>

			{/* Middle glow ring */}
			<div
				className={`absolute -inset-16 rounded-full blur-2xl opacity-50 transition-all duration-700 ${state.glow}`}
			/>

			{/* Inner glow ring */}
			<div
				className={`absolute -inset-12 rounded-full blur-xl opacity-60 transition-all duration-700 ${state.glow}`}
			/>

			{/* Main orb with gradient fill */}
			<div
				className={`relative z-10 flex h-72 w-72 items-center justify-center rounded-full transition-all duration-300 ${state.gradient} ${state.shadow} ${
					shouldPulse ? 'animate-pulse-gentle' : ''
				}`}
			>
				{/* Inner light source */}
				<div className="absolute inset-0 rounded-full opacity-50 bg-[radial-gradient(circle_at_35%_35%,rgba(255,255,255,0.15),transparent_70%)]" />

				{/* Mic icon with glow */}
				<span className="material-symbols-outlined relative z-20 text-[120px] text-cyan-100 opacity-95 drop-shadow-[0_0_30px_rgba(0,240,255,0.4)] animate-breathing">
					mic
				</span>

				{/* Subtle waveform pulse (active state) */}
				{shouldPulse && (
					<div className="absolute inset-0 rounded-full animate-pulse-ring border-2 border-cyan-300/30 opacity-60" />
				)}
			</div>

			{/* Bottom accent glow */}
			<div className="absolute top-1/2 left-1/2 -translate-x-1/2 translate-y-12 w-96 h-32 bg-gradient-to-t from-cyan-400/10 to-transparent blur-3xl opacity-40 pointer-events-none" />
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
}: {
	runtimeState: RuntimeState;
	connectionState: RuntimeStore['connectionState'];
	errorMessage: string | null;
	isStartingTurn: boolean;
	onSpeak: () => void;
	onStop: () => void;
	onDisconnect: () => void;
	onConnect: () => void;
}) {
	const lastUpdatedAt = useRuntimeStore((s) => s.lastUpdatedAt);
	const latencyMs = lastUpdatedAt ? Math.max(0, Date.now() - lastUpdatedAt) : null;

	return (
		<div className="relative flex h-full min-h-0 flex-col overflow-y-auto bg-[#0A0A0A] text-[#e5e2e1]">
			{/* Shared atmospheric background */}
			<div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_40%,rgba(0,200,240,0.08),transparent_50%)]" />
			<div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-slate-950 via-black to-black" />
			<svg className="pointer-events-none absolute inset-0 opacity-15" preserveAspectRatio="none" viewBox="0 0 1000 1000">
				<defs>
					<linearGradient id="waveGrad2" x1="0%" y1="0%" x2="0%" y2="100%">
						<stop offset="0%" stopColor="rgba(0,240,255,0.08)" />
						<stop offset="100%" stopColor="rgba(0,240,255,0.01)" />
					</linearGradient>
				</defs>
				<path d="M0,650 Q250,600 500,650 T1000,650 L1000,1000 L0,1000 Z" fill="url(#waveGrad2)" />
				<path d="M0,750 Q250,700 500,750 T1000,750 L1000,1000 L0,1000 Z" fill="rgba(0,240,255,0.02)" />
			</svg>
			<div className="pointer-events-none absolute left-0 top-1/3 h-96 w-96 rounded-full bg-cyan-400/5 blur-3xl opacity-40" />
			<div className="pointer-events-none absolute right-0 top-2/3 h-96 w-96 rounded-full bg-indigo-400/5 blur-3xl opacity-30" />

			{/* Header */}
			<header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-cyan-400/15 bg-black/60 px-8 backdrop-blur-lg">
				<div>
					<h1 className="text-[20px] font-extrabold tracking-tight text-transparent bg-clip-text bg-gradient-to-r from-cyan-300 via-cyan-200 to-blue-300">
						JARVIS V2
					</h1>
				</div>

				<div className="flex items-center gap-4 text-slate-300">
					<span className={`rounded-full border px-3 py-1 text-[11px] font-medium transition-all ${statusPillTone[runtimeState]}`}>
						{runtimeDescriptions[runtimeState]}
					</span>
					<span className="text-xs text-slate-500 font-mono">{latencyMs !== null ? `${latencyMs}ms` : '—'}</span>
					<button
						type="button"
						onClick={() => setHashView('diagnostics')}
						className="rounded-full border border-cyan-400/20 bg-cyan-400/8 px-3 py-1 text-[11px] text-cyan-200 transition-all hover:border-cyan-300/40 hover:bg-cyan-400/15 hover:text-cyan-100"
					>
						Diagnostics
					</button>
				</div>
			</header>

			{/* Main content - centered with breathing room */}
			<main className="min-h-[calc(100vh-64px)] flex flex-col items-center justify-center px-8 py-12">
				<div className="relative flex flex-col items-center justify-center gap-12 max-w-2xl">
					{/* Orb - the emotional center */}
					<AssistantOrb runtimeState={runtimeState} />

					{/* Status section - clean and minimal */}
					<div className="text-center space-y-4 w-full">
						<h2 className="text-3xl font-bold tracking-tight text-slate-50">{runtimeDescriptions[runtimeState]}</h2>
						<p className="text-sm text-slate-400 leading-relaxed">
							{runtimeState === 'idle'
								? 'Awaiting your voice command'
								: runtimeState === 'listening'
									? 'Capturing your voice stream…'
									: runtimeState === 'thinking'
										? 'Analyzing your input…'
										: runtimeState === 'speaking'
											? 'Playing your response…'
											: runtimeState === 'disconnected'
												? 'Reconnecting to backend…'
												: ''}
						</p>
					</div>

					{/* Control buttons - balanced spacing */}
					<div className="flex items-center gap-6 flex-wrap justify-center pt-4">
						<button
							type="button"
							onClick={() => void onSpeak()}
							disabled={isStartingTurn || connectionState === 'disconnected'}
							className="rounded-full px-8 py-3 bg-gradient-to-br from-cyan-500/25 to-cyan-400/10 border border-cyan-300/40 text-cyan-50 font-semibold text-sm shadow-[0_0_40px_rgba(0,240,255,0.15),inset_0_1px_0_rgba(255,255,255,0.1)] transition-all duration-200 hover:from-cyan-500/35 hover:to-cyan-400/15 hover:shadow-[0_0_60px_rgba(0,240,255,0.25)] hover:scale-105 active:scale-95 disabled:opacity-40 disabled:cursor-not-allowed"
						>
							{isStartingTurn ? 'Listening…' : 'Start Conversation'}
						</button>

						<button
							type="button"
							onClick={onStop}
							className="rounded-full px-8 py-3 bg-rose-500/15 border border-rose-300/30 text-rose-200 font-semibold text-sm shadow-[0_0_30px_rgba(244,63,94,0.10)] transition-all duration-200 hover:bg-rose-500/20 hover:border-rose-300/50 hover:shadow-[0_0_40px_rgba(244,63,94,0.15)] hover:scale-105 active:scale-95"
						>
							Stop Speech
						</button>

						<button
							type="button"
							onClick={onDisconnect}
							className="rounded-full px-8 py-3 bg-slate-500/10 border border-slate-400/20 text-slate-200 font-semibold text-sm shadow-[0_0_30px_rgba(255,255,255,0.05)] transition-all duration-200 hover:bg-slate-500/15 hover:border-slate-300/40 hover:shadow-[0_0_40px_rgba(255,255,255,0.10)] hover:scale-105 active:scale-95"
						>
							Disconnect
						</button>
					</div>
				</div>
			</main>
		</div>
	);
}

export function JarvisWorkspace() {
	const view = useWorkspaceView();
	const activeView = view as WorkspaceView;
	const sidebarSection = activeView === 'diagnostics' ? 'diagnostics' : 'assistant';
	const runtimeState = useRuntimeStore((state: RuntimeStore) => state.runtimeState);
	const connectionState = useRuntimeStore((state: RuntimeStore) => state.connectionState);
	const backendHealth = useRuntimeStore((state: RuntimeStore) => state.backendHealth);
	const backendHealthMessage = useRuntimeStore((state: RuntimeStore) => state.backendHealthMessage);
	const errorMessage = useRuntimeStore((state: RuntimeStore) => state.errorMessage);
	const diagnostics = useRuntimeStore((state: RuntimeStore) => state.diagnostics);
	const websocketUrl = useRuntimeStore((state: RuntimeStore) => state.websocketUrl);
	const backendUrl = useRuntimeStore((state: RuntimeStore) => state.backendUrl);
	const lastUpdatedAt = useRuntimeStore((state: RuntimeStore) => state.lastUpdatedAt);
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
		setVoiceBanner('Stopping playback.');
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

	// Keep the dashboard shell stable and swap only the right pane.
	return (
		<div className="flex h-screen overflow-hidden bg-[#0A0A0A] md:pl-64">
			<SystemCoreSidebar activeSection={sidebarSection} onNavigate={setHashView} />

			{/* Right side: Active workspace */}
			<div className="flex-1 min-h-0 overflow-y-auto flex flex-col">
				{activeView === 'diagnostics' ? (
					<DiagnosticsFullScreen
						runtimeState={runtimeState}
						connectionState={connectionState}
						backendHealth={backendHealth}
						backendHealthMessage={backendHealthMessage}
						backendUrl={backendUrl}
						websocketUrl={websocketUrl}
						diagnostics={diagnostics}
						lastUpdatedAt={lastUpdatedAt}
						errorMessage={errorMessage}
						onAssistant={() => setHashView('assistant')}
					/>
				) : activeView === 'settings' ? (
					<div className="flex h-full items-center justify-center bg-[#0A0A0A] p-8">
						<div className="w-full max-w-xl rounded-3xl border border-white/10 bg-white/[0.03] p-8 text-center shadow-[0_0_80px_rgba(0,0,0,0.35)] backdrop-blur-xl">
							<div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-cyan-400/20 bg-cyan-400/10">
								<span className="material-symbols-outlined text-cyan-300 text-[28px]">settings</span>
							</div>
							<h3 className="text-2xl font-semibold text-slate-50">Settings</h3>
							<p className="mt-3 text-sm leading-6 text-slate-400">System preferences and configuration will live here.</p>
							<div className="mt-6 flex justify-center gap-3">
								<button type="button" onClick={() => setHashView('assistant')} className="rounded-full border border-white/10 px-5 py-2 text-sm text-slate-200 transition-all hover:bg-white/5">
									Back to Assistant
								</button>
							</div>
						</div>
					</div>
				) : (
					<AssistantScreen
						runtimeState={runtimeState}
						connectionState={connectionState}
						errorMessage={errorMessage}
						isStartingTurn={isStartingTurn}
						onSpeak={() => void handleSpeak()}
						onStop={handleStop}
						onDisconnect={disconnect}
						onConnect={connect}
					/>
				)}
			</div>
		</div>
	);
}
