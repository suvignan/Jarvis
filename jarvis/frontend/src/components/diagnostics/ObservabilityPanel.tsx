import { memo } from 'react';
import type { RuntimeStore } from '../../state/useRuntimeStore.js';
import { StatusOverviewCards } from './StatusOverviewCards.js';
import { RuntimeEventTimeline } from './RuntimeEventTimeline.js';
import { PipelineFlowVisualization } from './PipelineFlowVisualization.js';
import { AdvancedLogsSection } from './AdvancedLogsSection.js';

interface ObservabilityPanelProps {
	runtimeState: RuntimeStore['runtimeState'];
	connectionState: RuntimeStore['connectionState'];
	backendHealth: RuntimeStore['backendHealth'];
	backendHealthMessage: string;
	backendUrl: string;
	websocketUrl: string;
	diagnostics: RuntimeStore['diagnostics'];
	lastUpdatedAt: number;
	errorMessage: string | null;
}

export const ObservabilityPanel = memo(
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
	}: ObservabilityPanelProps) => {
		return (
			<aside className="flex h-full flex-col gap-5 rounded-2xl border border-white/10 bg-white/6 p-5 shadow-runtime backdrop-blur-xl">
				{/* Header */}
				<div className="border-b border-white/10 pb-4">
					<div className="flex items-center justify-between gap-3">
						<div>
							<p className="text-[11px] uppercase tracking-[0.34em] text-slate-400">Realtime Observability</p>
							<p className="mt-1 text-sm text-slate-200">Live runtime diagnostics & telemetry</p>
						</div>
					</div>
				</div>

				{/* Status Overview Cards */}
				<div>
					<StatusOverviewCards
						runtimeState={runtimeState}
						connectionState={connectionState}
						backendHealth={backendHealth}
						lastUpdatedAt={lastUpdatedAt}
					/>
				</div>

				{/* Health Message */}
				{backendHealthMessage && (
					<div className={`rounded-lg border px-3 py-2 text-xs ${
						backendHealth === 'healthy'
							? 'border-emerald-300/30 bg-emerald-400/10 text-emerald-200'
							: backendHealth === 'degraded'
								? 'border-amber-300/30 bg-amber-400/10 text-amber-200'
								: 'border-rose-300/30 bg-rose-400/10 text-rose-200'
					}`}>
						{backendHealthMessage}
					</div>
				)}

				{/* Error Banner */}
				{errorMessage && (
					<div className="rounded-lg border border-rose-300/30 bg-rose-400/10 px-3 py-2 text-xs text-rose-200">
						{errorMessage}
					</div>
				)}

				{/* Pipeline Flow Visualization */}
				<PipelineFlowVisualization runtimeState={runtimeState} />

				{/* Event Timeline */}
				<div className="flex-1 min-h-0">
					<RuntimeEventTimeline diagnostics={diagnostics} />
				</div>

				{/* Advanced Logs */}
				<AdvancedLogsSection
					diagnostics={diagnostics}
					websocketUrl={websocketUrl}
					backendUrl={backendUrl}
					connectionState={connectionState}
				/>
			</aside>
		);
	},
);

ObservabilityPanel.displayName = 'ObservabilityPanel';
