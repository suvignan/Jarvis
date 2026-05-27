export type BackendHealthResponse = {
	status?: string;
	service?: string;
	version?: string;
	timestamp?: string;
	services?: Record<string, { status?: string; message?: string }>;
};

const normalizeBaseUrl = (baseUrl: string) => baseUrl.replace(/\/$/, '');

export const getRuntimeApiBaseUrl = () => `${getRuntimeBaseUrl()}/api`;

export const getRuntimeBaseUrl = () => normalizeBaseUrl(import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8002');
export const getRuntimeWebSocketUrl = () => import.meta.env.VITE_RUNTIME_WS_URL || 'ws://127.0.0.1:8002/api/runtime/ws';

export const getRuntimeBrowserApiBaseUrl = () => import.meta.env.VITE_API_BASE_URL || '/api';

export async function fetchBackendHealth(signal?: AbortSignal): Promise<BackendHealthResponse> {
	const response = await fetch(`${getRuntimeBrowserApiBaseUrl()}/health`, { signal });
	if (!response.ok) {
		throw new Error(`Backend health check failed with ${response.status}`);
	}
	return response.json() as Promise<BackendHealthResponse>;
}