import type { RuntimeStore } from '../state/useRuntimeStore.js';
import { useRuntimeStore } from '../state/useRuntimeStore.js';

const timeFormat = new Intl.DateTimeFormat(undefined, {
	hour: '2-digit',
	minute: '2-digit',
	second: '2-digit',
});

export function TranscriptTimeline() {
	const transcriptEntries = useRuntimeStore((state: RuntimeStore) => state.transcriptEntries);
	const transcriptDraft = useRuntimeStore((state: RuntimeStore) => state.transcriptDraft);
	const assistantTokens = useRuntimeStore((state: RuntimeStore) => state.assistantTokens);
	const assistantStreams = useRuntimeStore((state: RuntimeStore) => state.assistantStreams);
	
	// Compute assistantDraft on render (avoids O(n²) concatenation)
	const assistantDraft = assistantTokens.join('');

	return (
		<div className="space-y-3">
			{transcriptEntries.length === 0 && !transcriptDraft && assistantStreams.length === 0 && !assistantDraft ? (
				<div className="rounded-2xl border border-dashed border-white/10 bg-black/15 px-5 py-8 text-center text-sm text-slate-500">
					Waiting for live runtime events.
				</div>
			) : null}

			{transcriptEntries.map((entry) => (
				<div key={entry.id} className="rounded-2xl border border-white/8 bg-black/20 px-4 py-3 shadow-runtime">
					<div className="flex items-center justify-between text-xs uppercase tracking-[0.22em] text-slate-500">
						<span>{entry.role}</span>
						<span>{timeFormat.format(entry.createdAt)}</span>
					</div>
					<p className="mt-2 text-sm leading-6 text-slate-100">{entry.text}</p>
				</div>
			))}

			{transcriptDraft ? (
				<div className="rounded-2xl border border-cyan-300/20 bg-cyan-400/10 px-4 py-3 shadow-runtime">
					<div className="flex items-center justify-between text-xs uppercase tracking-[0.22em] text-cyan-200/70">
						<span>Live transcript</span>
						<span>partial</span>
					</div>
					<p className="mt-2 text-sm leading-6 text-cyan-50">{transcriptDraft}<span className="ml-1 inline-block h-4 w-[1px] animate-pulse bg-cyan-100 align-middle" /></p>
				</div>
			) : null}

			{assistantStreams.map((entry) => (
				<div key={entry.id} className="rounded-2xl border border-emerald-300/20 bg-emerald-400/10 px-4 py-3 shadow-runtime">
					<div className="flex items-center justify-between text-xs uppercase tracking-[0.22em] text-emerald-200/70">
						<span>Assistant</span>
						<span>{entry.final ? 'final' : 'streaming'}</span>
					</div>
					<p className="mt-2 text-sm leading-6 text-emerald-50">{entry.text}</p>
				</div>
			))}

			{assistantDraft ? (
				<div className="rounded-2xl border border-emerald-300/20 bg-emerald-400/10 px-4 py-3 shadow-runtime">
					<div className="flex items-center justify-between text-xs uppercase tracking-[0.22em] text-emerald-200/70">
						<span>Assistant</span>
						<span>streaming</span>
					</div>
					<p className="mt-2 text-sm leading-6 text-emerald-50">{assistantDraft}<span className="ml-1 inline-block h-4 w-[1px] animate-pulse bg-emerald-100 align-middle" /></p>
				</div>
			) : null}
		</div>
	);
}