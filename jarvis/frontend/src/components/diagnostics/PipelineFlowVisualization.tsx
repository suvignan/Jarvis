import { memo } from 'react';
import type { RuntimeState } from '../../runtime/runtimeTypes.js';

interface PipelineFlowVisualizationProps {
	runtimeState: RuntimeState;
}

type PipelineStage = 'mic' | 'stt' | 'llm' | 'tts' | 'playback';

const getPipelineStageFromRuntime = (state: RuntimeState): PipelineStage | null => {
	switch (state) {
		case 'listening':
			return 'mic';
		case 'transcribing':
			return 'stt';
		case 'thinking':
			return 'llm';
		case 'responding':
			return 'llm';
		case 'speaking':
			return 'playback';
		default:
			return null;
	}
};

const stageConfig: Record<PipelineStage, { label: string; icon: string }> = {
	mic: { label: 'Microphone', icon: 'mic' },
	stt: { label: 'Speech→Text', icon: 'transcribe' },
	llm: { label: 'Language Model', icon: 'psychology' },
	tts: { label: 'Text→Speech', icon: 'record_voice_over' },
	playback: { label: 'Playback', icon: 'volume_up' },
};

const stageOrder: PipelineStage[] = ['mic', 'stt', 'llm', 'tts', 'playback'];

function PipelineStageBox({ stage, isActive, isProcessed }: { stage: PipelineStage; isActive: boolean; isProcessed: boolean }) {
	const config = stageConfig[stage];

	return (
		<div className="flex flex-col items-center gap-2">
			<div
				className={`flex h-14 w-14 items-center justify-center rounded-xl border transition-all duration-300 ${
					isActive
						? 'border-cyan-300/50 bg-cyan-400/20 shadow-[0_0_16px_rgba(0,240,255,0.3)]'
						: isProcessed
							? 'border-emerald-300/30 bg-emerald-400/10'
							: 'border-white/10 bg-white/5'
				}`}
			>
				<span className={`material-symbols-outlined text-[22px] ${isActive ? 'text-cyan-300 animate-pulse' : isProcessed ? 'text-emerald-300' : 'text-slate-400'}`}>
					{config.icon}
				</span>
			</div>
			<p className={`text-[10px] font-medium uppercase tracking-[0.1em] ${isActive ? 'text-cyan-300' : isProcessed ? 'text-emerald-300' : 'text-slate-400'}`}>{config.label}</p>
		</div>
	);
}

export const PipelineFlowVisualization = memo(({ runtimeState }: PipelineFlowVisualizationProps) => {
	const activeStage = getPipelineStageFromRuntime(runtimeState);

	const isStageProcessed = (stage: PipelineStage): boolean => {
		if (!activeStage) return false;
		const activeIndex = stageOrder.indexOf(activeStage);
		const stageIndex = stageOrder.indexOf(stage);
		return stageIndex < activeIndex;
	};

	const isStageActive = (stage: PipelineStage): boolean => {
		return stage === activeStage;
	};

	return (
		<div className="rounded-2xl border border-white/10 bg-white/5 px-4 py-6 backdrop-blur-sm">
			<div className="mb-4 px-1">
				<p className="text-[10px] uppercase tracking-[0.2em] text-slate-500">Pipeline Flow</p>
			</div>

			<div className="flex items-center justify-between">
				{stageOrder.map((stage, index) => (
					<div key={stage} className="flex items-center gap-3">
						<PipelineStageBox stage={stage} isActive={isStageActive(stage)} isProcessed={isStageProcessed(stage)} />
						{index < stageOrder.length - 1 && <div className={`h-0.5 w-4 ${isStageProcessed(stageOrder[index + 1]) ? 'bg-emerald-400/40' : 'bg-white/10'}`} />}
					</div>
				))}
			</div>

			<div className="mt-5 rounded-lg bg-black/20 px-3 py-2">
				<p className="text-center text-xs font-medium text-slate-300">
					{runtimeState === 'idle' ? 'Idle — Ready for input' : runtimeState === 'listening' ? 'Listening to microphone...' : runtimeState === 'transcribing' ? 'Converting speech to text...' : runtimeState === 'thinking' ? 'Running language model...' : runtimeState === 'responding' ? 'Streaming model response...' : runtimeState === 'speaking' ? 'Playing audio output...' : 'Standby'}
				</p>
			</div>
		</div>
	);
});

PipelineFlowVisualization.displayName = 'PipelineFlowVisualization';
