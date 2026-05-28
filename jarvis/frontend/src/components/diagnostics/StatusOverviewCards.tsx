import { memo } from 'react';
import type { RuntimeState, ConnectionState } from '../../runtime/runtimeTypes.js';

interface StatusOverviewCardsProps {
	runtimeState: RuntimeState;
	connectionState: ConnectionState;
	backendHealth: 'unknown' | 'healthy' | 'degraded' | 'unhealthy';
	lastUpdatedAt: number;
}

const getStatusIconAndColor = (health: 'unknown' | 'healthy' | 'degraded' | 'unhealthy') => {
	switch (health) {
		case 'healthy':
			return { icon: 'check_circle', color: 'text-emerald-400', bgColor: 'bg-emerald-400/10', borderColor: 'border-emerald-300/20' };
		case 'degraded':
			return { icon: 'warning', color: 'text-amber-400', bgColor: 'bg-amber-400/10', borderColor: 'border-amber-300/20' };
		case 'unhealthy':
			return { icon: 'error', color: 'text-rose-400', bgColor: 'bg-rose-400/10', borderColor: 'border-rose-300/20' };
		default:
			return { icon: 'help', color: 'text-slate-400', bgColor: 'bg-slate-400/10', borderColor: 'border-slate-300/20' };
	}
};

const getRuntimeStateIcon = (state: RuntimeState) => {
	switch (state) {
		case 'idle':
			return 'check_circle';
		case 'listening':
			return 'mic';
		case 'transcribing':
			return 'transcribe';
		case 'thinking':
			return 'psychology';
		case 'responding':
			return 'chat_bubble';
		case 'speaking':
			return 'volume_up';
		case 'interrupted':
			return 'block';
		case 'reconnecting':
			return 'sync';
		case 'disconnected':
			return 'cloud_off';
		default:
			return 'help';
	}
};

const getRuntimeStateColor = (state: RuntimeState) => {
	switch (state) {
		case 'idle':
			return 'text-slate-400';
		case 'listening':
			return 'text-cyan-400';
		case 'transcribing':
			return 'text-cyan-400';
		case 'thinking':
			return 'text-indigo-400';
		case 'responding':
			return 'text-emerald-400';
		case 'speaking':
			return 'text-rose-400';
		case 'interrupted':
			return 'text-amber-400';
		case 'reconnecting':
			return 'text-slate-400';
		case 'disconnected':
			return 'text-slate-500';
		default:
			return 'text-slate-400';
	}
};

const getConnectionStatusIcon = (state: ConnectionState) => {
	switch (state) {
		case 'connected':
			return { icon: 'check_circle', color: 'text-emerald-400', label: 'Connected' };
		case 'connecting':
			return { icon: 'sync', color: 'text-amber-400 animate-spin', label: 'Connecting' };
		case 'reconnecting':
			return { icon: 'sync', color: 'text-amber-400 animate-spin', label: 'Reconnecting' };
		case 'disconnected':
			return { icon: 'cloud_off', color: 'text-rose-400', label: 'Disconnected' };
		default:
			return { icon: 'help', color: 'text-slate-400', label: 'Unknown' };
	}
};

function StatusCard({
	label,
	value,
	icon,
	color,
	borderColor,
	bgColor,
}: {
	label: string;
	value: string;
	icon: string;
	color: string;
	borderColor: string;
	bgColor: string;
}) {
	return (
		<div className={`flex flex-col rounded-xl border ${borderColor} ${bgColor} px-3 py-2.5 transition-all duration-300`}>
			<div className="flex items-center gap-2">
				<span className={`material-symbols-outlined text-[16px] ${color}`}>{icon}</span>
				<span className="text-[10px] uppercase tracking-[0.2em] text-slate-400">{label}</span>
			</div>
			<p className={`mt-1 text-sm font-medium ${color}`}>{value}</p>
		</div>
	);
}

export const StatusOverviewCards = memo(({ runtimeState, connectionState, backendHealth, lastUpdatedAt }: StatusOverviewCardsProps) => {
	const backendStatus = getStatusIconAndColor(backendHealth);
	const connectionStatus = getConnectionStatusIcon(connectionState);
	const runtimeIcon = getRuntimeStateIcon(runtimeState);
	const runtimeColor = getRuntimeStateColor(runtimeState);

	const now = Date.now();
	const latencyMs = now - lastUpdatedAt;
	const latencyDisplay = latencyMs < 1000 ? `${latencyMs}ms` : `${(latencyMs / 1000).toFixed(1)}s`;

	return (
		<div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
			<StatusCard label="Runtime" value={runtimeState} icon={runtimeIcon} color={runtimeColor} borderColor="border-white/10" bgColor="bg-white/5" />
			<StatusCard
				label="Backend"
				value={backendHealth}
				icon={backendStatus.icon}
				color={backendStatus.color}
				borderColor={backendStatus.borderColor}
				bgColor={backendStatus.bgColor}
			/>
			<StatusCard
				label="WebSocket"
				value={connectionStatus.label}
				icon={connectionStatus.icon}
				color={connectionStatus.color}
				borderColor="border-white/10"
				bgColor="bg-white/5"
			/>
			<StatusCard label="Latency" value={latencyDisplay} icon="schedule" color="text-slate-400" borderColor="border-white/10" bgColor="bg-white/5" />
		</div>
	);
});

StatusOverviewCards.displayName = 'StatusOverviewCards';
