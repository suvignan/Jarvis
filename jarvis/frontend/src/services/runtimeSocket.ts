import { createEntryId, type RuntimeEventEnvelope } from '../runtime/runtimeTypes.js';

type RuntimeSocketHandlers = {
	onOpen?: () => void;
	onClose?: () => void;
	onError?: (error: Event) => void;
	onEvent?: (event: RuntimeEventEnvelope) => void;
};

type RuntimeSocketOptions = {
	url: string;
	handlers?: RuntimeSocketHandlers;
	reconnectDelayMs?: number;
};

const defaultReconnectDelayMs = 1200;

const normalizeEvent = (payload: unknown): RuntimeEventEnvelope => {
	if (typeof payload === 'string') {
		try {
			return normalizeEvent(JSON.parse(payload));
		} catch {
			return {
				type: 'log',
				timestamp: Date.now(),
				payload: { message: payload },
				raw: payload,
			};
		}
	}

	if (payload && typeof payload === 'object') {
		const record = payload as Record<string, unknown>;
		const eventType = typeof record.type === 'string'
			? record.type
			: typeof record.event === 'string'
				? record.event
				: typeof record.kind === 'string'
					? record.kind
					: 'unknown';

		return {
			type: eventType as RuntimeEventEnvelope['type'],
			timestamp: typeof record.timestamp === 'number' ? record.timestamp : Date.now(),
			payload: record,
			raw: payload,
		};
	}

	return {
		type: 'unknown',
		timestamp: Date.now(),
		payload: { value: payload },
		raw: payload,
	};
};

export class RuntimeSocketClient {
	private socket: WebSocket | null = null;
	private reconnectTimer: number | null = null;
	private readonly handlers: RuntimeSocketHandlers;
	private readonly reconnectDelayMs: number;
	private shouldReconnect = true;
	private suppressReconnectOnce = false;

	constructor(private readonly options: RuntimeSocketOptions) {
		this.handlers = options.handlers || {};
		this.reconnectDelayMs = options.reconnectDelayMs ?? defaultReconnectDelayMs;
	}

	connect() {
		this.shouldReconnect = true;
		if (this.reconnectTimer !== null) {
			window.clearTimeout(this.reconnectTimer);
			this.reconnectTimer = null;
		}
		
		// CRITICAL: Clean up any stale socket BEFORE creating new one
		// This prevents orphaned connections that hold references and memory
		if (this.socket) {
			this.suppressReconnectOnce = true;
			// Detach all event handlers first (prevents orphaned listeners)
			this.socket.onopen = null;
			this.socket.onmessage = null;
			this.socket.onerror = null;
			this.socket.onclose = null;
			
			// Try to close gracefully, but don't block/throw
			try {
				if (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING) {
					this.socket.close(1000, 'Client reconnecting');
				}
			} catch (err) {
				// Ignore close errors
			}
			
			// Clear the reference
			this.socket = null;
		}

		// Double-check we're not already connecting
		// if (this.socket && (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)) {
		// 	return;
		// }

		const socket = new WebSocket(this.options.url);
		this.socket = socket;
		socket.onopen = () => {
			if (this.socket !== socket) {
				return;
			}
			this.handlers.onOpen?.();
		};
		socket.onmessage = (message) => {
			if (this.socket !== socket) {
				return;
			}
			this.handlers.onEvent?.(normalizeEvent(message.data));
		};
		socket.onerror = (event) => {
			if (this.socket !== socket) {
				return;
			}
			this.handlers.onError?.(event);
		};
		socket.onclose = () => {
			if (this.socket !== socket) {
				return;
			}
			this.handlers.onClose?.();
			this.socket = null;
			if (this.suppressReconnectOnce) {
				this.suppressReconnectOnce = false;
				return;
			}
			if (this.shouldReconnect) {
				this.reconnectTimer = window.setTimeout(() => this.connect(), this.reconnectDelayMs);
			}
		};
	}

	disconnect() {
		this.shouldReconnect = false;
		this.suppressReconnectOnce = true;
		
		// Clear any pending reconnect timer
		if (this.reconnectTimer !== null) {
			window.clearTimeout(this.reconnectTimer);
			this.reconnectTimer = null;
		}
		
		// Clean up socket completely
		if (this.socket) {
			// Detach all handlers
			this.socket.onopen = null;
			this.socket.onmessage = null;
			this.socket.onerror = null;
			this.socket.onclose = null;
			
			// Close gracefully
			try {
				this.socket.close(1000, 'Client disconnect');
			} catch (err) {
				// Ignore
			}
			
			this.socket = null;
		}
	}

	send(payload: Record<string, unknown>) {
		if (!this.socket || this.socket.readyState !== WebSocket.OPEN) {
			return false;
		}
		this.socket.send(JSON.stringify({ id: createEntryId('msg'), ...payload }));
		return true;
	}
}

export const createRuntimeSocketClient = (options: RuntimeSocketOptions) => new RuntimeSocketClient(options);