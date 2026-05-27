import type { RuntimeStore } from '../state/useRuntimeStore.js';
import { useRuntimeStore } from '../state/useRuntimeStore.js';

export function DiagnosticsPanel() {
	const diagnostics = useRuntimeStore((state: RuntimeStore) => state.diagnostics);
	const backendHealth = useRuntimeStore((state: RuntimeStore) => state.backendHealth);
	const backendHealthMessage = useRuntimeStore((state: RuntimeStore) => state.backendHealthMessage);
	const connectionState = useRuntimeStore((state: RuntimeStore) => state.connectionState);
	const websocketUrl = useRuntimeStore((state: RuntimeStore) => state.websocketUrl);
	const lastEventLabel = useRuntimeStore((state: RuntimeStore) => state.lastEventLabel);

	return (
		<aside className="rounded-2xl border border-white/10 bg-white/6 p-4 shadow-runtime backdrop-blur-xl">
			<div className="flex items-center justify-between">
				<div>
					<p className="text-[11px] uppercase tracking-[0.32em] text-slate-400">Runtime Diagnostics</p>
					<p className="mt-1 text-sm text-slate-200">Minimal surface, high signal.</p>
				</div>
				<div className="rounded-full border border-white/10 bg-black/20 px-2 py-1 text-[11px] text-slate-300">{connectionState}</div>
			</div>

			<div className="mt-4 grid gap-3 text-sm text-slate-300">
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
				) : (
					diagnostics.map((entry: RuntimeStore['diagnostics'][number]) => (
						<div key={entry.id} className="rounded-xl border border-white/8 bg-black/20 px-3 py-2">
							<p className="text-xs uppercase tracking-[0.25em] text-slate-500">{entry.label}</p>
							<p className="mt-1 text-sm text-slate-200">{entry.value}</p>
						</div>
					))
				)}
			</div>
		</aside>
	);
}