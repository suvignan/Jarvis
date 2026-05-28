import { memo, useState } from 'react';
import type { RuntimeStore } from '../../state/useRuntimeStore.js';

interface AdvancedLogsSectionProps {
	diagnostics: RuntimeStore['diagnostics'];
	websocketUrl: string;
	backendUrl: string;
	connectionState: RuntimeStore['connectionState'];
}

export const AdvancedLogsSection = memo(({ diagnostics, websocketUrl, backendUrl, connectionState }: AdvancedLogsSectionProps) => {
	const [isExpanded, setIsExpanded] = useState(false);

	const detailDiagnostics = diagnostics.slice(0, 3);
	const hiddenCount = diagnostics.length - detailDiagnostics.length;

	return (
		<div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm">
			<button
				type="button"
				onClick={() => setIsExpanded(!isExpanded)}
				className="flex w-full items-center justify-between px-4 py-3 transition-colors hover:bg-white/8"
			>
				<div className="flex items-center gap-3">
					<span className="material-symbols-outlined text-[18px] text-slate-400">code</span>
					<div className="text-left">
						<p className="text-xs font-medium uppercase tracking-[0.1em] text-slate-300">Advanced Logs</p>
						<p className="mt-0.5 text-[10px] text-slate-500">{diagnostics.length} entries — {hiddenCount} more below</p>
					</div>
				</div>
				<span
					className={`material-symbols-outlined text-[18px] text-slate-400 transition-transform duration-300 ${
						isExpanded ? 'rotate-180' : ''
					}`}
				>
					expand_more
				</span>
			</button>

			{isExpanded && (
				<div className="border-t border-white/10 px-4 py-4">
					<div className="space-y-3">
						{/* Connection Info */}
						<div className="rounded-lg bg-black/30 px-3 py-2.5 font-mono text-xs">
							<p className="text-slate-400">WebSocket</p>
							<p className="mt-1 break-all text-slate-300">{websocketUrl}</p>
							<p className="mt-2 text-slate-400">Status</p>
							<p className="mt-0.5 text-slate-300">{connectionState}</p>
						</div>

						{/* Backend Info */}
						<div className="rounded-lg bg-black/30 px-3 py-2.5 font-mono text-xs">
							<p className="text-slate-400">Backend URL</p>
							<p className="mt-1 break-all text-slate-300">{backendUrl}</p>
						</div>

						{/* Recent Diagnostics */}
						{detailDiagnostics.length > 0 && (
							<div className="rounded-lg bg-black/30 px-3 py-2.5">
								<p className="text-xs text-slate-400">Recent Diagnostics</p>
								<div className="mt-2 space-y-1 font-mono text-xs">
									{detailDiagnostics.map((entry) => (
										<div key={entry.id} className="rounded bg-black/20 px-2 py-1">
											<p className="text-slate-500">
												<span className="text-cyan-400">{entry.label}</span>: <span className="text-slate-300">{entry.value}</span>
											</p>
										</div>
									))}
								</div>
							</div>
						)}

						{/* Timestamp Reference */}
						<div className="rounded-lg bg-black/30 px-3 py-2.5 text-xs">
							<p className="text-slate-400">Last Updated</p>
							<p className="mt-1 font-mono text-slate-300">{new Date().toLocaleString()}</p>
						</div>
					</div>
				</div>
			)}
		</div>
	);
});

AdvancedLogsSection.displayName = 'AdvancedLogsSection';
