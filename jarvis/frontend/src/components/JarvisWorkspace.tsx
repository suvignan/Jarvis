import { useEffect, useRef, useState } from 'react';

import { useConnect, useDisconnect, useRefreshHealth } from '../hooks/useRuntimeActions.js';
import type { RuntimeState, TranscriptEntry } from '../runtime/runtimeTypes.js';
import type { RuntimeStore } from '../state/useRuntimeStore.js';
import { useRuntimeStore } from '../state/useRuntimeStore.js';
import { requestVoiceTurnWithBrowserAudio, resolveRuntimeAudioUrl } from '../services/voiceApi.js';
import { RuntimeIndicator } from './RuntimeIndicator.js';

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

const phaseAccent: Record<RuntimeState, string> = {
	idle: 'from-white/20 via-white/10 to-white/20',
	listening: 'from-cyan-300/35 via-cyan-200/20 to-transparent',
	transcribing: 'from-cyan-300/35 via-cyan-200/20 to-transparent',
	thinking: 'from-indigo-300/40 via-indigo-200/20 to-transparent',
	responding: 'from-emerald-300/40 via-emerald-200/20 to-transparent',
	speaking: 'from-rose-300/40 via-rose-200/20 to-transparent',
	interrupted: 'from-amber-300/40 via-amber-200/20 to-transparent',
	reconnecting: 'from-slate-300/30 via-slate-200/10 to-transparent',
	disconnected: 'from-slate-300/30 via-slate-200/10 to-transparent',
};

const sidebarItems = [
	{ id: 'assistant', label: 'Assistant', icon: 'smart_toy' },
	{ id: 'diagnostics', label: 'Diagnostics', icon: 'monitoring' },
	{ id: 'settings', label: 'Settings', icon: 'settings' },
	{ id: 'logs', label: 'Logs', icon: 'terminal' },
] as const;

const transcriptTimeFormatter = new Intl.DateTimeFormat(undefined, {
	hour: '2-digit',
	minute: '2-digit',
	second: '2-digit',
});

function setHashView(view: WorkspaceView) {
	window.location.hash = view === 'assistant' ? '#assistant' : '#diagnostics';
}

function useWorkspaceView() {
	const [view, setView] = useState<WorkspaceView>(() => (window.location.hash === '#diagnostics' ? 'diagnostics' : 'assistant'));

	useEffect(() => {
		const handleHashChange = () => {
			setView(window.location.hash === '#diagnostics' ? 'diagnostics' : 'assistant');
		};

		window.addEventListener('hashchange', handleHashChange);
		handleHashChange();
		return () => window.removeEventListener('hashchange', handleHashChange);
	}, []);

	return view;
}

function AssistantOrb({ runtimeState }: { runtimeState: RuntimeState }) {
	return (
		<div className="relative flex items-center justify-center">
			<div className={`absolute inset-0 rounded-full bg-gradient-to-br ${phaseAccent[runtimeState]} blur-3xl`} />
			<div className="absolute h-[26rem] w-[26rem] rounded-full border border-cyan-300/10 bg-[radial-gradient(circle_at_center,rgba(0,240,255,0.18),rgba(10,10,10,0.92)_68%)] shadow-[0_0_80px_rgba(0,240,255,0.14)]" />
			<div className="absolute h-[18rem] w-[18rem] rounded-full border border-cyan-300/20 animate-pulse" />
			<div className="absolute h-[22rem] w-[22rem] rounded-full border border-cyan-300/10 animate-[pulse_4s_ease-in-out_infinite]" />
			<button
				type="button"
				className="group relative z-10 flex h-44 w-44 items-center justify-center rounded-full border border-cyan-200/50 bg-[radial-gradient(circle_at_35%_35%,rgba(0,240,255,0.30),rgba(18,18,18,0.95)_72%)] shadow-[0_0_0_1px_rgba(0,240,255,0.12),0_0_40px_rgba(0,240,255,0.18)] transition duration-300 hover:scale-[1.015] hover:border-cyan-100/70"
				aria-label="Assistant orb"
			>
				<span className="material-symbols-outlined text-[68px] text-cyan-100 opacity-90 transition-opacity group-hover:opacity-100">mic</span>
				<svg className="pointer-events-none absolute inset-0 h-full w-full -rotate-90" viewBox="0 0 100 100">
					<circle cx="50" cy="50" r="46" fill="none" stroke="rgba(255,255,255,0.12)" strokeWidth="2" />
					<circle cx="50" cy="50" r="46" fill="none" stroke="#00F0FF" strokeDasharray="300" strokeDashoffset="200" strokeWidth="2" className="transition-all duration-1000 group-hover:stroke-dashoffset-[50]" />
				</svg>
			</button>
		</div>
	);
}

function Waveform({ runtimeState, level = 1 }: { runtimeState: RuntimeState; level?: number }) {
	const bars = [14, 28, 48, 72, 88, 60, 42, 18];
	const accent = runtimeState === 'idle' ? 'bg-white/20' : runtimeState === 'speaking' ? 'bg-rose-300/80' : runtimeState === 'responding' ? 'bg-emerald-300/80' : 'bg-cyan-300/80';

	return (
		<div className="flex items-end gap-2 rounded-2xl border border-white/10 bg-black/20 px-4 py-4">
			{bars.map((height, index) => {
				const adjusted = Math.max(8, Math.min(100, height * level));
				return (
					<div
						key={`${runtimeState}-${index}`}
						className={`w-3 rounded-full ${accent} transition-all duration-500`}
						style={{ height: `${adjusted}%`, opacity: 0.35 + (index % 4) * 0.15 }}
					/>
				);
			})}
		</div>
	);
}

function TranscriptTimeline({ entries, draft, assistantTokens, streams }: {
	entries: TranscriptEntry[];
	draft: string;
	assistantTokens: string[];
	streams: RuntimeStore['assistantStreams'];
}) {
	const assistantDraft = assistantTokens.join('');

	return (
		<div className="space-y-3">
			{entries.length === 0 && !draft && streams.length === 0 && !assistantDraft ? (
				<div className="rounded-2xl border border-dashed border-white/10 bg-black/15 px-5 py-8 text-center text-sm text-slate-500">
					Waiting for live runtime events.
				</div>
			) : null}

			{entries.map((entry) => (
				<div key={entry.id} className="rounded-2xl border border-white/8 bg-black/20 px-4 py-3 shadow-runtime">
					<div className="flex items-center justify-between text-[11px] uppercase tracking-[0.24em] text-slate-500">
						<span>{entry.role}</span>
						<span>{transcriptTimeFormatter.format(entry.createdAt)}</span>
					</div>
					<p className="mt-2 text-sm leading-6 text-slate-100">{entry.text}</p>
				</div>
			))}

			{draft ? (
				<div className="rounded-2xl border border-cyan-300/20 bg-cyan-400/10 px-4 py-3 shadow-runtime">
					<div className="flex items-center justify-between text-[11px] uppercase tracking-[0.24em] text-cyan-200/70">
						<span>Live transcript</span>
						<span>partial</span>
					</div>
					<p className="mt-2 text-sm leading-6 text-cyan-50">
						{draft}
						<span className="ml-1 inline-block h-4 w-[1px] animate-pulse bg-cyan-100 align-middle" />
					</p>
				</div>
			) : null}

			{streams.map((entry) => (
				<div key={entry.id} className="rounded-2xl border border-emerald-300/20 bg-emerald-400/10 px-4 py-3 shadow-runtime">
					<div className="flex items-center justify-between text-[11px] uppercase tracking-[0.24em] text-emerald-200/70">
						<span>Assistant</span>
						<span>{entry.final ? 'final' : 'streaming'}</span>
					</div>
					<p className="mt-2 text-sm leading-6 text-emerald-50">{entry.text}</p>
				</div>
			))}

			{assistantDraft ? (
				<div className="rounded-2xl border border-emerald-300/20 bg-emerald-400/10 px-4 py-3 shadow-runtime">
					<div className="flex items-center justify-between text-[11px] uppercase tracking-[0.24em] text-emerald-200/70">
						<span>Assistant</span>
						<span>streaming</span>
					</div>
					<p className="mt-2 text-sm leading-6 text-emerald-50">
						{assistantDraft}
						<span className="ml-1 inline-block h-4 w-[1px] animate-pulse bg-emerald-100 align-middle" />
					</p>
				</div>
			) : null}
		</div>
	);
}

function DiagnosticsSummary({
	runtimeState,
	connectionState,
	backendHealth,
	backendHealthMessage,
	lastEventLabel,
	websocketUrl,
	diagnostics,
}: Pick<RuntimeStore, 'runtimeState' | 'connectionState' | 'backendHealth' | 'backendHealthMessage' | 'lastEventLabel' | 'websocketUrl' | 'diagnostics'>) {
	return (
		<aside className="rounded-2xl border border-white/10 bg-white/6 p-4 shadow-runtime backdrop-blur-xl">
			<div className="flex items-center justify-between gap-3">
				<div>
					<p className="text-[11px] uppercase tracking-[0.34em] text-slate-400">Runtime Diagnostics</p>
					<p className="mt-1 text-sm text-slate-200">Minimal signal, live state.</p>
				</div>
				<div className={`rounded-full border px-2 py-1 text-[11px] ${statusPillTone[runtimeState]}`}>{runtimeDescriptions[runtimeState]}</div>
			</div>

			<div className="mt-4 grid gap-3 text-sm text-slate-300">
				<div className="flex items-center justify-between rounded-xl bg-black/20 px-3 py-2">
					<span>Connection</span>
					<span className="text-slate-100">{connectionState}</span>
				</div>
				<div className="flex items-center justify-between rounded-xl bg-black/20 px-3 py-2">
					<span>Backend</span>
					<span className="text-slate-100">{backendHealth}</span>
				</div>
				<p className="-mt-1 px-3 text-xs leading-5 text-slate-500">{backendHealthMessage}</p>
				<div className="flex items-center justify-between rounded-xl bg-black/20 px-3 py-2">
					<span>WebSocket</span>
					<span className="truncate text-right text-slate-100">{websocketUrl}</span>
				</div>
				<div className="flex items-center justify-between rounded-xl bg-black/20 px-3 py-2">
					<span>Last event</span>
					<span className="text-slate-100">{lastEventLabel}</span>
				</div>
			</div>

			<div className="mt-4 space-y-2">
				{diagnostics.length === 0 ? (
					<p className="text-sm text-slate-500">No diagnostics yet.</p>
				) : diagnostics.slice(0, 4).map((entry) => (
					<div key={entry.id} className="rounded-xl border border-white/8 bg-black/20 px-3 py-2">
						<p className="text-[11px] uppercase tracking-[0.24em] text-slate-500">{entry.label}</p>
						<p className="mt-1 text-sm text-slate-200">{entry.value}</p>
					</div>
				))}
			</div>
		</aside>
	);
}

function AssistantScreen({
	runtimeState,
	connectionState,
	backendHealth,
	backendHealthMessage,
	lastEventLabel,
	errorMessage,
	transcriptEntries,
	transcriptDraft,
	assistantTokens,
	assistantStreams,
	diagnostics,
	websocketUrl,
	voiceBanner,
	isStartingTurn,
	onSpeak,
	onStop,
	onRefreshHealth,
	onDisconnect,
	onConnect,
	view,
}: {
	runtimeState: RuntimeState;
	connectionState: RuntimeStore['connectionState'];
	backendHealth: RuntimeStore['backendHealth'];
	backendHealthMessage: string;
	lastEventLabel: string;
	errorMessage: string | null;
	transcriptEntries: TranscriptEntry[];
	transcriptDraft: string;
	assistantTokens: string[];
	assistantStreams: RuntimeStore['assistantStreams'];
	diagnostics: RuntimeStore['diagnostics'];
	websocketUrl: string;
	voiceBanner: string | null;
	isStartingTurn: boolean;
	onSpeak: () => void;
	onStop: () => void;
	onRefreshHealth: () => Promise<void>;
	onDisconnect: () => void;
	onConnect: () => void;
	view: WorkspaceView;
}) {
	return (
		<main className="min-h-screen overflow-hidden bg-[#0A0A0A] text-[#e5e2e1]">
			<div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_50%,rgba(0,240,255,0.07),transparent_58%),linear-gradient(to_bottom,#0A0A0A_0%,#131313_100%)]" />
			<div className="absolute inset-0 bg-runtime-grid bg-[size:72px_72px] opacity-15" />
			<div className="relative flex min-h-screen">
				<aside className="hidden w-64 shrink-0 flex-col border-r border-white/10 bg-[rgba(18,18,18,0.72)] px-4 py-6 backdrop-blur-[40px] md:flex">
					<div className="mb-8 px-1">
						<div className="mb-2 flex items-center gap-3">
							<div className="flex h-10 w-10 items-center justify-center overflow-hidden rounded-full border border-white/10 bg-slate-800/80">
								<span className="material-symbols-outlined text-cyan-300" style={{ fontVariationSettings: '"FILL" 1' }}>memory</span>
							</div>
							<div>
								<h2 className="text-[24px] font-semibold leading-8 text-[#e5e2e1]">System Core</h2>
								<p className="font-mono text-[12px] uppercase tracking-[0.24em] text-slate-400">V2.0.4 Online</p>
							</div>
						</div>
					</div>
					<nav className="flex flex-1 flex-col gap-1">
						{sidebarItems.slice(0, 2).map((item) => {
							const active = item.id === view;
							return (
								<button
									key={item.id}
									type="button"
									onClick={() => setHashView(item.id as WorkspaceView)}
									className={`flex items-center gap-3 border-r-2 p-4 text-left font-mono text-[12px] uppercase tracking-[0.14em] transition-all ${active ? 'translate-x-1 border-cyan-300 bg-cyan-300/10 text-cyan-100 shadow-[0_0_15px_rgba(0,240,255,0.2)]' : 'border-transparent text-slate-400 hover:bg-white/5 hover:text-[#e5e2e1]'}`}
								>
									<span className="material-symbols-outlined text-[18px]">{item.icon}</span>
									{item.label}
								</button>
							);
						})}
						<div className="mt-6 px-4">
							<button type="button" className="flex w-full items-center justify-center gap-2 rounded-md bg-gradient-to-r from-[#3B82F6] to-[#A855F7] px-4 py-2 text-[14px] font-medium text-white transition-opacity hover:opacity-90">
								<span className="material-symbols-outlined text-[18px]">add</span>
								NEW TASK
							</button>
						</div>
					</nav>
					<div className="mt-auto border-t border-white/10 pt-3">
						{sidebarItems.slice(2).map((item) => (
							<button key={item.id} type="button" className="flex w-full items-center gap-3 p-4 text-left font-mono text-[12px] uppercase tracking-[0.14em] text-slate-400 transition-colors hover:bg-white/5 hover:text-[#e5e2e1]">
								<span className="material-symbols-outlined text-[18px]">{item.icon}</span>
								{item.label}
							</button>
						))}
					</div>
				</aside>

				<div className="flex min-w-0 flex-1 flex-col">
					<header className="sticky top-0 z-50 flex h-16 items-center justify-between border-b border-white/10 bg-[rgba(18,18,18,0.72)] px-6 backdrop-blur-[20px]">
						<div className="flex items-center gap-3">
							<h1 className="text-[24px] font-black leading-none text-transparent bg-clip-text bg-gradient-to-r from-[#3B82F6] to-[#A855F7]">JARVIS V2</h1>
							<span className={`hidden rounded-full border px-2 py-1 text-[11px] uppercase tracking-[0.22em] md:inline-flex ${statusPillTone[runtimeState]}`}>{runtimeDescriptions[runtimeState]}</span>
						</div>

						<div className="flex items-center gap-2 text-cyan-200">
							<RuntimeIndicator state={runtimeState} label={runtimeDescriptions[runtimeState]} />
							<span className="rounded-full border border-white/10 bg-black/20 px-3 py-1 text-[11px] uppercase tracking-[0.22em] text-slate-300">{connectionState}</span>
							<button type="button" onClick={() => void onRefreshHealth()} className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-[11px] uppercase tracking-[0.18em] text-slate-200 transition hover:border-cyan-200/30 hover:bg-cyan-400/10">Refresh</button>
							<button type="button" onClick={() => setHashView('diagnostics')} className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-[11px] uppercase tracking-[0.18em] text-slate-200 transition hover:border-cyan-200/30 hover:bg-cyan-400/10">Diagnostics</button>
							<div className="ml-2 h-8 w-8 overflow-hidden rounded-full border border-white/10 bg-slate-800">
								<img alt="User profile" className="h-full w-full object-cover" src="https://lh3.googleusercontent.com/aida-public/AB6AXuDQkPz6vfbkByPicPqJ6qZDDf8jGkeO1aGmjoxmz344rHAnsbicHxM5dv5X5mmBxTx7Ge9LRx7fH2eK7e6DBjaj9m-LQPkoA4haaGSw_nbNTlElvbyd4JNfDxKy7iyTeDR84U65yjTCUYA9mpMktVvr4CAJbCtQVOxIws84HZ3gOClBjCPdS3-A5ja4OTKL1uxV-HIF1cI_NNIY0CapbXZX9gOyWEw7nuY94gDwbvsHXV1leG_88LDL6OgLn7pBqt_PjuEb7HmoVBnf" />
							</div>
						</div>
					</header>

					<div className="grid flex-1 gap-6 px-6 py-5 lg:grid-cols-[minmax(0,1fr)_320px]">
						<section className="relative flex min-h-[calc(100vh-6.5rem)] min-w-0 flex-col overflow-hidden rounded-[28px] border border-white/10 bg-[rgba(18,18,18,0.72)] shadow-runtime backdrop-blur-[20px]">
							<div className="absolute inset-0 bg-[radial-gradient(circle_at_top,rgba(0,240,255,0.06),transparent_46%)]" />
							<div className="relative flex flex-1 flex-col gap-6 p-6">
								<div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4">
									<div>
										<p className="font-mono text-[11px] uppercase tracking-[0.34em] text-slate-500">Conversation</p>
										<p className="mt-1 text-[18px] text-[#f1ecea]">{runtimeDescriptions[runtimeState]}</p>
									</div>
									<div className="text-right text-xs text-slate-500">
										<p>Realtime UI</p>
										<p>Low-latency streaming</p>
									</div>
								</div>

								{voiceBanner ? (
									<div className={`rounded-2xl border px-4 py-3 text-sm ${statusPillTone[runtimeState]}`}>{voiceBanner}</div>
								) : null}

								{connectionState === 'reconnecting' ? (
									<div className="rounded-2xl border border-cyan-300/20 bg-cyan-400/10 px-4 py-3 text-sm text-cyan-100">WebSocket is reconnecting. State will resync automatically.</div>
								) : null}

								{errorMessage ? (
									<div className="rounded-2xl border border-rose-300/20 bg-rose-400/10 px-4 py-3 text-sm text-rose-100">{errorMessage}</div>
								) : null}

								<div className="grid flex-1 gap-6 xl:grid-cols-[minmax(0,1fr)_420px]">
									<div className="flex min-w-0 flex-col items-center justify-center gap-6">
										<AssistantOrb runtimeState={runtimeState} />
										<div className="text-center">
											<p className="font-mono text-[11px] uppercase tracking-[0.34em] text-slate-500">{runtimeDescriptions[runtimeState]}</p>
											<p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">
												{runtimeState === 'speaking'
													? 'Assistant audio is playing back.'
													: runtimeState === 'responding'
														? 'Assistant tokens are arriving in real time.'
															: runtimeState === 'thinking'
																? 'Backend reasoning is in progress.'
																	: 'Speak naturally and the runtime will update this surface.'}
											</p>
										</div>

										<div className="flex flex-wrap items-center justify-center gap-3">
											<button type="button" onClick={() => void onSpeak()} disabled={isStartingTurn} className="rounded-full border border-cyan-200/30 bg-cyan-300/10 px-5 py-2 text-[14px] font-medium text-cyan-50 transition hover:border-cyan-200/50 hover:bg-cyan-300/15 disabled:cursor-not-allowed disabled:opacity-60">
												{isStartingTurn ? 'Listening...' : 'Start Conversation'}
											</button>
											<button type="button" onClick={onStop} className="rounded-full border border-rose-300/30 bg-rose-400/10 px-5 py-2 text-[14px] font-medium text-rose-100 transition hover:border-rose-200/50 hover:bg-rose-400/20">
												Stop Speech
											</button>
											{connectionState !== 'connected' ? (
												<button type="button" onClick={onConnect} className="rounded-full border border-white/10 bg-white/5 px-5 py-2 text-[14px] font-medium text-slate-100 transition hover:border-white/20 hover:bg-white/10">
													Reconnect
												</button>
											) : (
												<button type="button" onClick={onDisconnect} className="rounded-full border border-white/10 bg-white/5 px-5 py-2 text-[14px] font-medium text-slate-100 transition hover:border-white/20 hover:bg-white/10">
													Disconnect
												</button>
											)}
										</div>

										<div className="w-full max-w-2xl">
											<Waveform runtimeState={runtimeState} level={runtimeState === 'speaking' ? 1.15 : runtimeState === 'responding' ? 1 : runtimeState === 'listening' ? 0.85 : 0.65} />
										</div>
									</div>

									<div className="flex min-h-0 flex-col rounded-[24px] border border-white/10 bg-black/20 p-4 backdrop-blur-xl">
										<div className="flex items-center justify-between border-b border-white/10 pb-3">
											<span className="flex items-center gap-2 font-mono text-[12px] uppercase tracking-[0.3em] text-cyan-200">
												<span className="material-symbols-outlined text-[16px]">record_voice_over</span>
												Live Transcript
											</span>
											<span className="flex h-2 w-2 relative">
												<span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-cyan-300 opacity-75" />
												<span className="relative inline-flex h-2 w-2 rounded-full bg-cyan-300" />
											</span>
										</div>
										<div className="min-h-0 flex-1 overflow-y-auto pr-1 pt-4">
											<TranscriptTimeline entries={transcriptEntries} draft={transcriptDraft} assistantTokens={assistantTokens} streams={assistantStreams} />
										</div>
									</div>
								</div>

								<div className="grid gap-3 sm:grid-cols-3">
									<div className="rounded-2xl border border-white/10 bg-black/20 px-4 py-3">
										<p className="font-mono text-[11px] uppercase tracking-[0.28em] text-slate-500">Backend</p>
										<p className="mt-2 text-sm text-slate-100">{backendHealth}</p>
										<p className="mt-1 text-xs leading-5 text-slate-500">{backendHealthMessage}</p>
									</div>
									<div className="rounded-2xl border border-white/10 bg-black/20 px-4 py-3">
										<p className="font-mono text-[11px] uppercase tracking-[0.28em] text-slate-500">WebSocket</p>
										<p className="mt-2 truncate text-sm text-slate-100">{websocketUrl}</p>
										<p className="mt-1 text-xs leading-5 text-slate-500">{lastEventLabel}</p>
									</div>
									<div className="rounded-2xl border border-white/10 bg-black/20 px-4 py-3">
										<p className="font-mono text-[11px] uppercase tracking-[0.28em] text-slate-500">State</p>
										<p className="mt-2 text-sm text-slate-100">{runtimeState}</p>
										<p className="mt-1 text-xs leading-5 text-slate-500">{connectionState}</p>
									</div>
								</div>
							</div>

							<DiagnosticsSummary
								runtimeState={runtimeState}
								connectionState={connectionState}
								backendHealth={backendHealth}
								backendHealthMessage={backendHealthMessage}
								lastEventLabel={lastEventLabel}
								websocketUrl={websocketUrl}
								diagnostics={diagnostics}
							/>
						</section>
					</div>
				</div>
				</div>
			</main>
		);
	}

function DiagnosticsScreen({
	runtimeState,
	connectionState,
	backendHealth,
	backendHealthMessage,
	lastEventLabel,
	diagnostics,
	websocketUrl,
	onAssistant,
	view,
}: {
	runtimeState: RuntimeState;
	connectionState: RuntimeStore['connectionState'];
	backendHealth: RuntimeStore['backendHealth'];
	backendHealthMessage: string;
	lastEventLabel: string;
	diagnostics: RuntimeStore['diagnostics'];
	websocketUrl: string;
	onAssistant: () => void;
	view: WorkspaceView;
}) {
	const summaryCards = [
		{ label: 'CPU', value: '42%', tone: 'text-amber-300', bar: [20, 25, 15, 28, 10, 20] },
		{ label: 'GPU', value: '88%', tone: 'text-cyan-200', bar: [30, 10, 5, 15, 2, 8] },
		{ label: 'RAM', value: '32GB / 64GB', tone: 'text-emerald-300', bar: [30, 40, 50, 10, 10, 10] },
		{ label: 'VRAM', value: '14.2GB / 24GB', tone: 'text-blue-300', bar: [60, 55, 65, 60, 10] },
		{ label: 'TEMP', value: '68°C', tone: 'text-slate-100', path: true },
	];

	return (
		<main className="min-h-screen overflow-hidden bg-[#0A0A0A] text-[#e5e2e1]">
			<div className="absolute inset-0 bg-[radial-gradient(circle_at_top,rgba(0,240,255,0.06),transparent_46%)]" />
			<div className="absolute inset-0 bg-runtime-grid bg-[size:72px_72px] opacity-15" />
			<div className="relative flex min-h-screen">
				<aside className="hidden w-64 shrink-0 flex-col border-r border-white/10 bg-[rgba(18,18,18,0.72)] px-4 py-6 backdrop-blur-[40px] md:flex">
					<div className="mb-8 px-1">
						<div className="mb-2 flex items-center gap-3">
							<div className="flex h-10 w-10 items-center justify-center overflow-hidden rounded-full border border-white/10 bg-slate-800/80">
								<span className="material-symbols-outlined text-cyan-300" style={{ fontVariationSettings: '"FILL" 1' }}>memory</span>
							</div>
							<div>
								<h2 className="text-[24px] font-semibold leading-8 text-[#e5e2e1]">System Core</h2>
								<p className="font-mono text-[12px] uppercase tracking-[0.24em] text-slate-400">V2.0.4 Online</p>
							</div>
						</div>
					</div>
					<nav className="flex flex-1 flex-col gap-1">
						<button type="button" onClick={onAssistant} className={`flex items-center gap-3 border-r-2 p-4 text-left font-mono text-[12px] uppercase tracking-[0.14em] transition-all ${view === 'assistant' ? 'border-cyan-300 text-cyan-100' : 'border-transparent text-slate-400 hover:bg-white/5 hover:text-[#e5e2e1]'}`}>
							<span className="material-symbols-outlined text-[18px]">smart_toy</span>
							Assistant
						</button>
						<button type="button" className="flex items-center gap-3 border-r-2 border-cyan-300 bg-cyan-300/10 p-4 text-left font-mono text-[12px] uppercase tracking-[0.14em] text-cyan-100 shadow-[0_0_15px_rgba(0,240,255,0.2)]">
							<span className="material-symbols-outlined text-[18px]">monitoring</span>
							Diagnostics
						</button>
						<div className="mt-6 px-4">
							<button type="button" className="flex w-full items-center justify-center gap-2 rounded-md bg-gradient-to-r from-[#3B82F6] to-[#A855F7] px-4 py-2 text-[14px] font-medium text-white transition-opacity hover:opacity-90">
								<span className="material-symbols-outlined text-[18px]">add</span>
								NEW TASK
							</button>
						</div>
					</nav>
					<div className="mt-auto border-t border-white/10 pt-3">
						<button type="button" className="flex w-full items-center gap-3 p-4 text-left font-mono text-[12px] uppercase tracking-[0.14em] text-slate-400 transition-colors hover:bg-white/5 hover:text-[#e5e2e1]">
							<span className="material-symbols-outlined text-[18px]">settings</span>
							Settings
						</button>
						<button type="button" className="flex w-full items-center gap-3 p-4 text-left font-mono text-[12px] uppercase tracking-[0.14em] text-slate-400 transition-colors hover:bg-white/5 hover:text-[#e5e2e1]">
							<span className="material-symbols-outlined text-[18px]">terminal</span>
							Logs
						</button>
					</div>
				</aside>

				<div className="flex min-w-0 flex-1 flex-col">
					<header className="sticky top-0 z-50 flex h-16 items-center justify-between border-b border-white/10 bg-[rgba(18,18,18,0.72)] px-6 backdrop-blur-[20px]">
						<div className="flex items-center gap-3">
							<h1 className="text-[24px] font-black leading-none text-transparent bg-clip-text bg-gradient-to-r from-[#3B82F6] to-[#A855F7]">JARVIS V2</h1>
							<span className="hidden rounded-full border border-cyan-300/20 bg-cyan-400/10 px-2 py-1 text-[11px] uppercase tracking-[0.22em] text-cyan-100 md:inline-flex">Diagnostics</span>
						</div>
						<div className="flex items-center gap-2">
							<RuntimeIndicator state={runtimeState} label={runtimeDescriptions[runtimeState]} />
							<span className="rounded-full border border-white/10 bg-black/20 px-3 py-1 text-[11px] uppercase tracking-[0.22em] text-slate-300">{connectionState}</span>
							<button type="button" onClick={onAssistant} className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-[11px] uppercase tracking-[0.18em] text-slate-200 transition hover:border-cyan-200/30 hover:bg-cyan-400/10">Assistant</button>
						</div>
					</header>

					<main className="flex-1 p-6">
						<div className="mx-auto grid max-w-7xl gap-6 xl:grid-cols-12">
							<div className="xl:col-span-12">
								<h2 className="flex items-center gap-3 text-[32px] font-semibold tracking-[-0.01em] text-[#f1ecea]">
									<span className="h-2 w-2 animate-pulse rounded-full bg-cyan-300" />
									Runtime Diagnostics
								</h2>
							</div>

							<div className="xl:col-span-12 grid gap-4 md:grid-cols-2 xl:grid-cols-5">
								{summaryCards.map((card) => (
									<div key={card.label} className={`rounded-xl border border-white/10 bg-[rgba(18,18,18,0.72)] p-5 shadow-runtime backdrop-blur-[20px] ${card.label === 'GPU' ? 'border-cyan-300/30 shadow-[0_0_10px_rgba(0,240,255,0.08)]' : ''}`}>
										<div className="flex items-start justify-between">
											<span className="font-mono text-[12px] uppercase tracking-[0.28em] text-slate-400">{card.label}</span>
											<span className={`font-mono text-[12px] ${card.tone}`}>{card.value}</span>
										</div>
										<div className="mt-4 h-10">
											{card.path ? (
												<svg className="h-full w-full" preserveAspectRatio="none" viewBox="0 0 100 30">
													<path d="M0,25 L30,20 L60,15 L100,5" fill="none" stroke="currentColor" strokeWidth="1.5" className="text-rose-300/70" />
												</svg>
											) : (
												<div className="flex h-full items-end gap-1">
													{card.bar?.map((value, index) => (
														<div key={`${card.label}-${index}`} className={`flex-1 rounded-t-sm ${card.label === 'GPU' ? 'bg-cyan-300/70' : card.label === 'RAM' ? 'bg-emerald-300/70' : card.label === 'VRAM' ? 'bg-blue-300/70' : 'bg-amber-300/70'}`} style={{ height: `${value}%` }} />
													))}
												</div>
											)}
										</div>
									</div>
								))}
							</div>

							<div className="xl:col-span-12 rounded-xl border border-white/10 bg-[rgba(18,18,18,0.72)] p-5 shadow-runtime backdrop-blur-[20px]">
								<h3 className="mb-6 font-mono text-[12px] uppercase tracking-[0.28em] text-slate-400">AI Pipeline Flow</h3>
								<div className="flex items-center gap-4 overflow-x-auto pb-1">
									{[
										{ icon: 'mic', label: 'Input', tone: 'text-slate-100', box: 'border-white/20 bg-slate-800/80' },
										{ icon: 'transcribe', label: 'Whisper-V3', tone: 'text-emerald-200', box: 'border-emerald-300/50 bg-emerald-400/10', note: '120ms STT' },
										{ icon: 'neurology', label: 'Llama-3-70B', tone: 'text-cyan-200', box: 'border-cyan-300 bg-cyan-400/10', note: '85 tok/s', large: true },
										{ icon: 'record_voice_over', label: 'XTTS-v2', tone: 'text-violet-200', box: 'border-violet-300/50 bg-violet-400/10', note: '250ms TTS' },
									].map((node, index) => (
										<>
											<div key={node.label} className="flex min-w-[130px] flex-1 flex-col items-center gap-2">
												<div className={`flex ${node.large ? 'h-16 w-16' : 'h-12 w-12'} items-center justify-center rounded-xl border ${node.box} shadow-[0_0_15px_rgba(255,255,255,0.04)]`}>
													<span className={`material-symbols-outlined ${node.tone}`} style={node.large ? { fontSize: '32px' } : undefined}>{node.icon}</span>
												</div>
												<span className={`font-mono text-[12px] uppercase tracking-[0.22em] ${node.tone}`}>{node.label}</span>
												{node.note ? <span className={`font-mono text-[10px] uppercase tracking-[0.22em] ${node.tone}/70`}>{node.note}</span> : null}
											</div>
											{index < 3 ? <div className="hidden h-px flex-1 bg-white/10 xl:block" /> : null}
										</>
									))}
								</div>
							</div>

							<div className="xl:col-span-8 overflow-hidden rounded-xl border border-white/5 bg-[#0e0e0e] shadow-runtime">
								<div className="flex items-center justify-between border-b border-white/5 bg-[rgba(18,18,18,0.72)] px-4 py-2">
									<div className="flex gap-2">
										<span className="h-2.5 w-2.5 rounded-full bg-rose-400/80" />
										<span className="h-2.5 w-2.5 rounded-full bg-amber-300/80" />
										<span className="h-2.5 w-2.5 rounded-full bg-emerald-400/80" />
									</div>
									<span className="font-mono text-[10px] text-slate-400">jarvis@core-v2: ~/runtime/logs</span>
									<span className="material-symbols-outlined text-[16px] text-slate-400">content_copy</span>
								</div>
								<div className="h-[300px] space-y-1 overflow-y-auto p-4 font-mono text-[12px] leading-relaxed">
									<div className="text-slate-300"><span className="text-emerald-300">[OK]</span> Core systems initialized. Hardware acceleration confirmed.</div>
									<div className="text-cyan-200"><span className="text-cyan-200">[INFO]</span> Loading model weights: Llama-3-70B-Instruct-GGUF...</div>
									<div className="text-slate-400">  -&gt; Memory mapped: 38.5 GB</div>
									<div className="text-slate-400">  -&gt; VRAM allocation: 22.1 GB</div>
									<div className="text-emerald-300"><span className="text-emerald-300">[OK]</span> Model loaded successfully in 4.2s.</div>
									<div className="text-cyan-200"><span className="text-cyan-200">[INFO]</span> Audio context stream opened on device hw:1,0</div>
									<div className="text-amber-300"><span className="text-amber-300">[WARN]</span> High ambient noise detected. Adjusting VAD threshold.</div>
									<div className="text-cyan-300"><span className="text-cyan-300">[USER]</span> "Hey Jarvis, run diagnostics on the orbital array."</div>
									<div className="text-cyan-200"><span className="text-cyan-200">[INFO]</span> STT processed in 145ms. Triggering semantic router.</div>
									<div className="text-violet-200"><span className="text-violet-200">[LLM]</span> Generating response... Tokens: 42, Speed: 88.5 t/s</div>
									<div className="animate-pulse text-slate-400">_</div>
								</div>
							</div>

							<div className="xl:col-span-4 rounded-xl border border-white/10 bg-[rgba(18,18,18,0.72)] p-5 shadow-runtime backdrop-blur-[20px]">
								<div className="flex items-center justify-between border-b border-white/10 pb-4">
									<h3 className="font-mono text-[12px] uppercase tracking-[0.28em] text-slate-400">Model Config</h3>
									<span className="rounded bg-emerald-400/20 px-2 py-0.5 font-mono text-[10px] text-emerald-300">ACTIVE</span>
								</div>
								<div className="mt-5 space-y-4">
									<div>
										<label className="mb-1 block font-mono text-[10px] uppercase text-slate-400">Primary Engine</label>
										<div className="flex cursor-pointer items-center justify-between rounded border border-white/10 bg-slate-800/80 px-3 py-2 hover:border-white/30">
											<span className="font-mono text-[12px] text-[#e5e2e1]">Llama-3-70B-Instruct</span>
											<span className="material-symbols-outlined text-slate-400">expand_more</span>
										</div>
									</div>
									<div>
										<div className="mb-1 flex items-end justify-between">
											<label className="block font-mono text-[10px] uppercase text-slate-400">Temperature</label>
											<span className="font-mono text-[12px] text-cyan-200">0.7</span>
										</div>
										<div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800/80"><div className="h-full w-[70%] bg-gradient-to-r from-[#3B82F6] to-cyan-300" /></div>
									</div>
									<div>
										<div className="mb-1 flex items-end justify-between">
											<label className="block font-mono text-[10px] uppercase text-slate-400">Context Window Limit</label>
											<span className="font-mono text-[12px] text-[#e5e2e1]">32,768</span>
										</div>
										<div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800/80"><div className="h-full w-full bg-white/20" /></div>
									</div>
									<div className="space-y-3 pt-2">
										<div className="flex items-center justify-between">
											<span className="font-mono text-[12px] text-[#e5e2e1]">Flash Attention</span>
											<div className="relative h-4 w-8 rounded-full border border-cyan-300/50 bg-cyan-400/20"><div className="absolute right-0.5 top-0.5 h-3 w-3 rounded-full bg-cyan-300 shadow-[0_0_5px_#00F0FF]" /></div>
										</div>
										<div className="flex items-center justify-between">
											<span className="font-mono text-[12px] text-slate-400">Continuous Listening</span>
											<div className="relative h-4 w-8 rounded-full border border-white/10 bg-slate-800/80"><div className="absolute left-0.5 top-0.5 h-3 w-3 rounded-full bg-slate-400" /></div>
										</div>
									</div>
								</div>
							</div>

							<div className="xl:col-span-12 rounded-xl border border-white/10 bg-[rgba(18,18,18,0.72)] p-5 shadow-runtime backdrop-blur-[20px]">
								<div className="flex items-start justify-between gap-4">
									<div>
										<p className="font-mono text-[11px] uppercase tracking-[0.34em] text-slate-500">Live Context</p>
										<p className="mt-2 text-sm text-slate-200">{backendHealthMessage}</p>
										<p className="mt-2 text-xs text-slate-500">Connection: {connectionState} · Last event: {lastEventLabel} · WS: {websocketUrl}</p>
									</div>
									<button type="button" onClick={onAssistant} className="rounded-full border border-white/10 bg-white/5 px-4 py-2 text-[11px] uppercase tracking-[0.18em] text-slate-200 transition hover:border-cyan-200/30 hover:bg-cyan-400/10">Back to Assistant</button>
								</div>
								<div className="mt-4 flex flex-wrap gap-2">
									{diagnostics.slice(0, 10).map((entry) => (
										<span key={entry.id} className="rounded border border-white/10 bg-slate-800/80 px-2 py-1 font-mono text-[10px] text-slate-200">{entry.label}</span>
									))}
								</div>
							</div>
						</div>
					</main>
				</div>
			</div>
		</main>
	);
}

export function JarvisWorkspace() {
	const view = useWorkspaceView();
	const runtimeState = useRuntimeStore((state: RuntimeStore) => state.runtimeState);
	const connectionState = useRuntimeStore((state: RuntimeStore) => state.connectionState);
	const backendHealth = useRuntimeStore((state: RuntimeStore) => state.backendHealth);
	const backendHealthMessage = useRuntimeStore((state: RuntimeStore) => state.backendHealthMessage);
	const lastEventLabel = useRuntimeStore((state: RuntimeStore) => state.lastEventLabel);
	const errorMessage = useRuntimeStore((state: RuntimeStore) => state.errorMessage);
	const transcriptEntries = useRuntimeStore((state: RuntimeStore) => state.transcriptEntries);
	const transcriptDraft = useRuntimeStore((state: RuntimeStore) => state.transcriptDraft);
	const assistantTokens = useRuntimeStore((state: RuntimeStore) => state.assistantTokens);
	const assistantStreams = useRuntimeStore((state: RuntimeStore) => state.assistantStreams);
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
			<DiagnosticsScreen
				runtimeState={runtimeState}
				connectionState={connectionState}
				backendHealth={backendHealth}
				backendHealthMessage={backendHealthMessage}
				lastEventLabel={lastEventLabel}
				diagnostics={diagnostics}
				websocketUrl={websocketUrl}
				onAssistant={() => setHashView('assistant')}
				view={view}
			/>
		);
	}

	return (
		<AssistantScreen
			runtimeState={runtimeState}
			connectionState={connectionState}
			backendHealth={backendHealth}
			backendHealthMessage={backendHealthMessage}
			lastEventLabel={lastEventLabel}
			errorMessage={errorMessage}
			transcriptEntries={transcriptEntries}
			transcriptDraft={transcriptDraft}
			assistantTokens={assistantTokens}
			assistantStreams={assistantStreams}
			diagnostics={diagnostics}
			websocketUrl={websocketUrl}
			voiceBanner={voiceBanner}
			isStartingTurn={isStartingTurn}
			onSpeak={() => void handleSpeak()}
			onStop={handleStop}
			onRefreshHealth={() => refreshHealth()}
			onDisconnect={disconnect}
			onConnect={connect}
			view={view}
		/>
	);
}