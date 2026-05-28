import { memo } from 'react';
import type { RuntimeState } from '../runtime/runtimeTypes.js';
import type { RuntimeStore } from '../state/useRuntimeStore.js';
import { useRuntimeStore } from '../state/useRuntimeStore.js';
import { RuntimeIndicator } from './RuntimeIndicator.js';
import { ObservabilityPanel } from './diagnostics/ObservabilityPanel.js';

interface DiagnosticsFullScreenProps {
	runtimeState: RuntimeState;
	connectionState: RuntimeStore['connectionState'];
	backendHealth: RuntimeStore['backendHealth'];
	backendHealthMessage: string;
	backendUrl: string;
	websocketUrl: string;
	diagnostics: RuntimeStore['diagnostics'];
	lastUpdatedAt: number;
	errorMessage: string | null;
	onAssistant: () => void;
}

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

export const DiagnosticsFullScreen = memo(
	({
		runtimeState,
		connectionState,
		backendHealth,
		backendHealthMessage,
		backendUrl,
		websocketUrl,
		diagnostics,
		lastUpdatedAt,
		errorMessage,
		onAssistant,
	}: DiagnosticsFullScreenProps) => {
		return (
				<main className="h-full overflow-y-auto bg-[#0A0A0A] text-[#e5e2e1]">
				<div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_50%,rgba(0,240,255,0.07),transparent_58%),linear-gradient(to_bottom,#0A0A0A_0%,#131313_100%)]" />
				<div className="absolute inset-0 bg-runtime-grid bg-[size:72px_72px] opacity-15" />
					<div className="relative flex min-h-screen">
					<div className="flex min-w-0 flex-1 flex-col">
						<header className="sticky top-0 z-50 flex h-16 items-center justify-between border-b border-white/10 bg-[rgba(18,18,18,0.72)] px-6 backdrop-blur-[20px]">
							<div className="flex items-center gap-3">
								<h1 className="text-[24px] font-black leading-none text-transparent bg-clip-text bg-gradient-to-r from-[#3B82F6] to-[#A855F7]">JARVIS V2</h1>
								<span className={`hidden rounded-full border px-2 py-1 text-[11px] uppercase tracking-[0.22em] md:inline-flex ${statusPillTone[runtimeState]}`}>
									{runtimeDescriptions[runtimeState]}
								</span>
							</div>

							<div className="flex items-center gap-2 text-cyan-200">
								<RuntimeIndicator state={runtimeState} label={runtimeDescriptions[runtimeState]} />
								<span className="rounded-full border border-white/10 bg-black/20 px-3 py-1 text-[11px] uppercase tracking-[0.22em] text-slate-300">{connectionState}</span>
								<button
									type="button"
									onClick={onAssistant}
									className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-[11px] uppercase tracking-[0.18em] text-slate-200 transition hover:border-cyan-200/30 hover:bg-cyan-400/10"
								>
									Assistant
								</button>
							</div>
						</header>

						<main className="flex-1 p-6 pb-10">
							<div className="mx-auto grid max-w-7xl gap-6 xl:grid-cols-12">
								<div className="xl:col-span-12">
									<h2 className="flex items-center gap-3 text-[32px] font-semibold tracking-[-0.01em] text-[#f1ecea]">
										<span className="h-2 w-2 animate-pulse rounded-full bg-cyan-300" />
										Realtime Observability
									</h2>
									<p className="mt-2 text-sm text-slate-400">Live runtime diagnostics, telemetry, and pipeline flow visualization</p>
								</div>

								<div className="xl:col-span-12 lg:col-span-8">
									<ObservabilityPanel
										runtimeState={runtimeState}
										connectionState={connectionState}
										backendHealth={backendHealth}
										backendHealthMessage={backendHealthMessage}
										backendUrl={backendUrl}
										websocketUrl={websocketUrl}
										diagnostics={diagnostics}
										lastUpdatedAt={lastUpdatedAt}
										errorMessage={errorMessage}
									/>
								</div>

						<div className="xl:col-span-12 lg:col-span-4 flex flex-col gap-4">
							{/* Quick Stats */}
							<div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm p-4">
								<p className="text-[10px] uppercase tracking-[0.2em] text-slate-500 mb-4">System Status</p>
								<div className="space-y-3">
									<div className="flex items-center justify-between">
										<span className="text-xs text-slate-400">Runtime</span>
										<span className={`text-xs font-medium ${statusPillTone[runtimeState]}`}>{runtimeDescriptions[runtimeState]}</span>
									</div>
									<div className="flex items-center justify-between">
										<span className="text-xs text-slate-400">Connection</span>
										<span className="text-xs font-medium text-slate-300">{connectionState}</span>
									</div>
									<div className="flex items-center justify-between">
										<span className="text-xs text-slate-400">Backend Health</span>
										<span className={`text-xs font-medium ${
											backendHealth === 'healthy' ? 'text-emerald-300' : 
											backendHealth === 'degraded' ? 'text-amber-300' : 
											'text-rose-300'
										}`}>{backendHealth}</span>
									</div>
									<div className="flex items-center justify-between">
										<span className="text-xs text-slate-400">Event Count</span>
										<span className="text-xs font-medium text-slate-300">{diagnostics.length}</span>
									</div>
								</div>
							</div>

							{/* About */}
							<div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm p-4">
								<p className="text-[10px] uppercase tracking-[0.2em] text-slate-500 mb-3">About This Panel</p>
								<p className="text-xs leading-5 text-slate-400">
									Realtime observability for Jarvis V2. Monitor runtime state, backend health, pipeline stages, and recent events. Toggle advanced logs for connection details and diagnostic history.
								</p>
							</div>
						</div>
					</div>
				</main>
			</div>
		</div>
	</main>
		);
	},
);

DiagnosticsFullScreen.displayName = 'DiagnosticsFullScreen';
