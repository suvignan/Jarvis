import React from 'react';

export type SystemCoreSection = 'assistant' | 'diagnostics' | 'settings' | 'logs';

interface SystemCoreSidebarProps {
	activeSection: SystemCoreSection;
	onNavigate: (section: SystemCoreSection) => void;
}

const sidebarItems: Array<{ id: SystemCoreSection; label: string; icon: string }> = [
	{ id: 'assistant', label: 'Assistant', icon: 'smart_toy' },
	{ id: 'diagnostics', label: 'Diagnostics', icon: 'monitoring' },
];

export function SystemCoreSidebar({ activeSection, onNavigate }: SystemCoreSidebarProps) {
	return (
		<aside className="hidden w-64 shrink-0 flex-col border-r border-white/10 bg-[rgba(18,18,18,0.72)] px-4 py-6 backdrop-blur-[40px] md:fixed md:left-0 md:top-0 md:z-20 md:flex md:h-screen">
			<div className="mb-8 px-1">
				<div className="mb-2 flex items-center gap-3">
					<div className="flex h-10 w-10 items-center justify-center overflow-hidden rounded-full border border-white/10 bg-slate-800/80">
						<span className="material-symbols-outlined text-cyan-300" style={{ fontVariationSettings: '"FILL" 1' }}>memory</span>
					</div>
					<div>
						<h2 className="text-[24px] font-semibold leading-8 text-[#e5e2e1]">System Core</h2>
						<p className="font-mono text-[12px] uppercase tracking-[0.24em] text-slate-400">V2.0.4 Online</p>
					</div>
				</div>
			</div>

			<nav className="flex flex-1 flex-col gap-1">
				{sidebarItems.map((item) => {
					const isActive = activeSection === item.id;
					return (
						<button
							key={item.id}
							type="button"
							onClick={() => onNavigate(item.id)}
							className={`flex items-center gap-3 border-r-2 p-4 text-left font-mono text-[12px] uppercase tracking-[0.14em] transition-all ${
								isActive 
									? 'border-cyan-300 bg-cyan-300/10 text-cyan-100 shadow-[0_0_15px_rgba(0,240,255,0.2)]'
									: 'border-transparent text-slate-400 hover:bg-white/5 hover:text-[#e5e2e1]'
							}`}
						>
							<span className="material-symbols-outlined text-[18px]">{item.icon}</span>
							{item.label}
						</button>
					);
				})}
				<div className="mt-6 px-4">
					<button type="button" className="flex w-full items-center justify-center gap-2 rounded-md bg-gradient-to-r from-[#3B82F6] to-[#A855F7] px-4 py-2 text-[14px] font-medium text-white transition-opacity hover:opacity-90">
						<span className="material-symbols-outlined text-[18px]">add</span>
						NEW TASK
					</button>
				</div>
			</nav>

			<div className="mt-auto border-t border-white/10 pt-3">
				<button type="button" onClick={() => onNavigate('settings')} className={`flex w-full items-center gap-3 p-4 text-left font-mono text-[12px] uppercase tracking-[0.14em] transition-colors ${activeSection === 'settings' ? 'bg-white/5 text-[#e5e2e1]' : 'text-slate-400 hover:bg-white/5 hover:text-[#e5e2e1]'}`}>
					<span className="material-symbols-outlined text-[18px]">settings</span>
					Settings
				</button>
				<button type="button" onClick={() => onNavigate('logs')} className={`flex w-full items-center gap-3 p-4 text-left font-mono text-[12px] uppercase tracking-[0.14em] transition-colors ${activeSection === 'logs' ? 'bg-white/5 text-[#e5e2e1]' : 'text-slate-400 hover:bg-white/5 hover:text-[#e5e2e1]'}`}>
					<span className="material-symbols-outlined text-[18px]">terminal</span>
					Logs
				</button>
			</div>

		</aside>
	);
}