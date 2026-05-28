import { memo, useMemo } from 'react';
import type { RuntimeEventType } from '../../runtime/runtimeTypes.js';
import type { DiagnosticEntry } from '../../runtime/runtimeTypes.js';

interface RuntimeEventTimelineProps {
	diagnostics: DiagnosticEntry[];
}

type EventCategory = 'system' | 'pipeline' | 'connection' | 'error';

const getEventCategory = (label: string): EventCategory => {
	if (label.includes('health') || label.includes('backend')) return 'system';
	if (label.includes('websocket') || label.includes('connection')) return 'connection';
	if (label.includes('error') || label.includes('failed')) return 'error';
	return 'pipeline';
};

const getCategoryIcon = (category: EventCategory) => {
	switch (category) {
		case 'system':
			return 'settings';
		case 'pipeline':
			return 'play_arrow';
		case 'connection':
			return 'cloud';
		case 'error':
			return 'warning';
		default:
			return 'info';
	}
};

const getCategoryColor = (category: EventCategory): string => {
	switch (category) {
		case 'system':
			return 'border-slate-300/20 bg-slate-400/10 text-slate-200';
		case 'pipeline':
			return 'border-cyan-300/20 bg-cyan-400/10 text-cyan-200';
		case 'connection':
			return 'border-emerald-300/20 bg-emerald-400/10 text-emerald-200';
		case 'error':
			return 'border-rose-300/20 bg-rose-400/10 text-rose-200';
		default:
			return 'border-white/10 bg-white/5 text-slate-200';
	}
};

const timeFormatter = new Intl.DateTimeFormat(undefined, {
	hour: '2-digit',
	minute: '2-digit',
	second: '2-digit',
});

function EventTimelineRow({ entry, category }: { entry: DiagnosticEntry; category: EventCategory }) {
	const icon = getCategoryIcon(category);
	const colorClasses = getCategoryColor(category);
	const timestamp = timeFormatter.format(new Date(entry.timestamp));

	return (
		<div className={`flex items-start gap-3 rounded-xl border px-3 py-2.5 transition-all duration-300 ${colorClasses}`}>
			<span className="material-symbols-outlined mt-0.5 text-[14px] shrink-0">{icon}</span>
			<div className="min-w-0 flex-1">
				<div className="flex items-center justify-between gap-2">
					<p className="text-xs font-medium uppercase tracking-[0.1em]">{entry.label}</p>
					<span className="text-[10px] font-mono text-slate-400">{timestamp}</span>
				</div>
				{entry.value && entry.value !== entry.label && (
					<p className="mt-1 truncate text-xs leading-4 opacity-90">{entry.value}</p>
				)}
			</div>
		</div>
	);
}

export const RuntimeEventTimeline = memo(({ diagnostics }: RuntimeEventTimelineProps) => {
	const categorizedEvents = useMemo(() => {
		return diagnostics.map((entry) => ({
			entry,
			category: getEventCategory(entry.label),
		}));
	}, [diagnostics]);

	if (diagnostics.length === 0) {
		return (
			<div className="rounded-xl border border-dashed border-white/10 bg-black/20 px-4 py-8 text-center">
				<span className="material-symbols-outlined mb-2 block text-[32px] text-slate-500">event_note</span>
				<p className="text-sm text-slate-500">No runtime events yet.</p>
				<p className="mt-1 text-xs text-slate-600">Events will appear as the runtime processes audio and messages.</p>
			</div>
		);
	}

	return (
		<div className="space-y-2">
			<div className="px-3 py-2">
				<p className="text-[10px] uppercase tracking-[0.2em] text-slate-500">Recent Activity</p>
			</div>
			<div className="max-h-[400px] space-y-2 overflow-y-auto pr-2">
				{categorizedEvents.map(({ entry, category }) => (
					<EventTimelineRow key={entry.id} entry={entry} category={category} />
				))}
			</div>
		</div>
	);
});

RuntimeEventTimeline.displayName = 'RuntimeEventTimeline';
