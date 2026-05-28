import React from 'react';

type SidebarSection = 'assistant' | 'diagnostics' | 'backend' | 'settings' | 'logs';

interface SidebarProps {
	activeSection: SidebarSection;
	onNavigate: (section: SidebarSection) => void;
}

const sidebarItems: Array<{ id: SidebarSection; label: string; icon: string; description: string }> = [
	{ id: 'assistant', label: 'Assistant', icon: 'smart_toy', description: 'Realtime AI' },
	{ id: 'diagnostics', label: 'Diagnostics', icon: 'activity_zone', description: 'Runtime state' },
	{ id: 'backend', label: 'Backend', icon: 'hub', description: 'Services' },
	{ id: 'settings', label: 'Settings', icon: 'settings', description: 'Config' },
	{ id: 'logs', label: 'Logs', icon: 'terminal', description: 'Output' },
];

export function Sidebar({ activeSection, onNavigate }: SidebarProps) {
	return (
		<aside className="fixed left-0 top-0 h-screen w-64 bg-gradient-to-b from-slate-950 via-slate-900 to-black border-r border-cyan-400/20 flex flex-col z-40 shadow-[inset_8px_0_24px_rgba(0,0,0,0.8)]">
			{/* Header */}
			<div className="flex items-center justify-center h-20 border-b border-cyan-400/10 px-4">
				<div className="text-center">
					<h2 className="text-sm font-extrabold tracking-widest text-cyan-300">JARVIS</h2>
					<p className="text-xs text-cyan-400/60 mt-0.5">V2 Runtime</p>
				</div>
			</div>

			{/* Navigation */}
			<nav className="flex-1 overflow-y-auto px-3 py-6 space-y-2.5">
				{sidebarItems.map((item) => {
					const isActive = activeSection === item.id;
					return (
						<button
							key={item.id}
							onClick={() => onNavigate(item.id)}
							className={`w-full group relative px-4 py-3 rounded-lg text-left transition-all duration-200 ${
								isActive
									? 'bg-cyan-500/20 border border-cyan-400/50 text-cyan-100 shadow-[0_0_20px_rgba(0,240,255,0.15)]'
									: 'bg-white/3 border border-cyan-400/10 text-slate-300 hover:bg-cyan-500/10 hover:border-cyan-400/30 hover:text-slate-200'
							}`}
						>
							{/* Glow effect on hover/active */}
							{isActive && (
								<div className="absolute inset-0 rounded-lg bg-cyan-400/10 blur-xl opacity-0 group-hover:opacity-100 transition-opacity duration-200 -z-10" />
							)}

							<div className="flex items-center gap-3">
								<span className="material-symbols-outlined text-lg flex-shrink-0">{item.icon}</span>
								<div className="flex-1 min-w-0">
									<p className="text-sm font-semibold">{item.label}</p>
									<p className="text-xs text-slate-400 mt-0.5">{item.description}</p>
								</div>
								{isActive && (
									<div className="w-2 h-2 rounded-full bg-cyan-300 animate-pulse-soft flex-shrink-0" />
								)}
							</div>
						</button>
					);
				})}
			</nav>

			{/* Footer with status indicator */}
			<div className="border-t border-cyan-400/10 px-4 py-4 space-y-3">
				<div className="text-xs space-y-1.5">
					<p className="text-slate-400 uppercase tracking-wider text-[10px] font-semibold">System</p>
					<div className="flex items-center gap-2.5">
						<div className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
						<span className="text-cyan-300 text-xs font-medium">Active</span>
					</div>
				</div>
			</div>
		</aside>
	);
}
