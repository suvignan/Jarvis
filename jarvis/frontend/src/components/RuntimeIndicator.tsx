import type { RuntimeState } from '../runtime/runtimeTypes.js';

const stateLabels: Record<RuntimeState, string> = {
	idle: 'Idle',
	listening: 'Listening',
	transcribing: 'Transcribing',
	thinking: 'Thinking',
	responding: 'Responding',
	speaking: 'Speaking',
	interrupted: 'Interrupted',
	reconnecting: 'Reconnecting',
	disconnected: 'Disconnected',
};

const stateTone: Record<RuntimeState, string> = {
	idle: 'bg-slate-400/20 text-slate-200 ring-slate-500/30',
	listening: 'bg-cyan-400/20 text-cyan-100 ring-cyan-300/30',
	transcribing: 'bg-amber-400/20 text-amber-100 ring-amber-300/30',
	thinking: 'bg-indigo-400/20 text-indigo-100 ring-indigo-300/30',
	responding: 'bg-emerald-400/20 text-emerald-100 ring-emerald-300/30',
	speaking: 'bg-rose-400/20 text-rose-100 ring-rose-300/30',
	interrupted: 'bg-orange-400/20 text-orange-100 ring-orange-300/30',
	reconnecting: 'bg-yellow-400/20 text-yellow-100 ring-yellow-300/30',
	disconnected: 'bg-red-400/20 text-red-100 ring-red-300/30',
};

type RuntimeIndicatorProps = {
	state: RuntimeState;
	label?: string;
};

export function RuntimeIndicator({ state, label }: RuntimeIndicatorProps) {
	return (
		<div className={`inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-medium ring-1 ${stateTone[state]}`}>
			<span className="h-2 w-2 rounded-full bg-current shadow-[0_0_18px_currentColor]" />
			<span>{label || stateLabels[state]}</span>
		</div>
	);
}