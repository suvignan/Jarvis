import type { RuntimeStore } from '../state/useRuntimeStore.js';
import { useRuntimeStore } from '../state/useRuntimeStore.js';
import { ObservabilityPanel } from './diagnostics/ObservabilityPanel.js';

export function DiagnosticsPanel() {
	const runtimeState = useRuntimeStore((state: RuntimeStore) => state.runtimeState);
	const connectionState = useRuntimeStore((state: RuntimeStore) => state.connectionState);
	const backendHealth = useRuntimeStore((state: RuntimeStore) => state.backendHealth);
	const backendHealthMessage = useRuntimeStore((state: RuntimeStore) => state.backendHealthMessage);
	const backendUrl = useRuntimeStore((state: RuntimeStore) => state.backendUrl);
	const websocketUrl = useRuntimeStore((state: RuntimeStore) => state.websocketUrl);
	const diagnostics = useRuntimeStore((state: RuntimeStore) => state.diagnostics);
	const lastUpdatedAt = useRuntimeStore((state: RuntimeStore) => state.lastUpdatedAt);
	const errorMessage = useRuntimeStore((state: RuntimeStore) => state.errorMessage);

	return (
		<ObservabilityPanel
			runtimeState={runtimeState}
			connectionState={connectionState}
			backendHealth={backendHealth}
			backendHealthMessage={backendHealthMessage}
			backendUrl={backendUrl}
			websocketUrl={websocketUrl}
			diagnostics={diagnostics}
			lastUpdatedAt={lastUpdatedAt}
			errorMessage={errorMessage}
		/>
	);
}