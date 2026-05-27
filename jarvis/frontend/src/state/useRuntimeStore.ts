import { create } from 'zustand';

import { fetchBackendHealth, getRuntimeBaseUrl, getRuntimeWebSocketUrl } from '../services/runtimeApi.js';
import { createRuntimeSocketClient } from '../services/runtimeSocket.js';
import {
	type AssistantStream,
	type ConnectionState,
	type DiagnosticEntry,
	type RuntimeEventEnvelope,
	type RuntimeSnapshot,
	type RuntimeState,
	type TranscriptEntry,
	createEntryId,
} from '../runtime/runtimeTypes.js';

type RuntimeStoreActions = {
	connect: () => void;
	disconnect: () => void;
	refreshHealth: () => Promise<void>;
	recordRuntimeEvent: (event: RuntimeEventEnvelope) => void;
	setRuntimeState: (state: RuntimeState) => void;
	setConnectionState: (state: ConnectionState) => void;
	setErrorMessage: (message: string | null) => void;
	appendTranscriptDraft: (text: string) => void;
	commitTranscriptEntry: (entry: Omit<TranscriptEntry, 'id' | 'createdAt'> & { createdAt?: number }) => void;
	appendAssistantToken: (text: string) => void;
	commitAssistantStream: () => void;
	addDiagnostic: (entry: Omit<DiagnosticEntry, 'id' | 'timestamp'> & { timestamp?: number }) => void;
	clearConversation: () => void;
};

type RuntimeStore = RuntimeSnapshot & RuntimeStoreActions;

const MAX_DIAGNOSTICS = 8;
const MAX_TRANSCRIPTS = 24;
const MAX_ASSISTANT_STREAMS = 12;

const initialState = {
	runtimeState: 'idle' as RuntimeState,
	connectionState: 'disconnected' as ConnectionState,
	backendHealth: 'unknown' as const,
  backendHealthMessage: 'Waiting for a health check.',
	backendUrl: getRuntimeBaseUrl(),
	websocketUrl: getRuntimeWebSocketUrl(),
	transcriptDraft: '',
	assistantTokens: [] as string[], // Use array buffer to avoid O(n²) concatenation
	assistantStreams: [] as AssistantStream[],
	transcriptEntries: [] as TranscriptEntry[],
	diagnostics: [] as DiagnosticEntry[],
	lastEventLabel: 'waiting',
	lastUpdatedAt: Date.now(),
	errorMessage: null as string | null,
};

let runtimeSocket: ReturnType<typeof createRuntimeSocketClient> | null = null;

const mergeDiagnostics = (entries: DiagnosticEntry[], next: DiagnosticEntry) => [next, ...entries].slice(0, MAX_DIAGNOSTICS);

const mergeTranscripts = (entries: TranscriptEntry[], next: TranscriptEntry) => [next, ...entries].slice(0, MAX_TRANSCRIPTS);

const mergeAssistantStreams = (entries: AssistantStream[], next: AssistantStream) => [next, ...entries].slice(0, MAX_ASSISTANT_STREAMS);

const updateLastEvent = (label: string) => ({ lastEventLabel: label, lastUpdatedAt: Date.now() });

const normalizeHealthStatus = (value: unknown) => {
  return value === 'healthy' || value === 'degraded' || value === 'unhealthy' ? value : 'unknown';
};

type BackendHealthSummary = {
  status: RuntimeSnapshot['backendHealth'];
  message: string;
};

const summarizeBackendHealth = (health: { status?: string; services?: Record<string, { status?: string; message?: string }> }): BackendHealthSummary => {
  const status = normalizeHealthStatus(health.status);
  const services = health.services ?? {};
  const serviceOrder = ['api', 'whisper', 'ollama', 'audio', 'tts'] as const;
  const problematicService = serviceOrder.find((serviceName) => {
    const service = services[serviceName];
    return service && (service.status === 'degraded' || service.status === 'unhealthy');
  });

  if (problematicService) {
    const service = services[problematicService];
    return {
      status: status,
      message: `${problematicService}: ${service?.message || service?.status || 'unavailable'}`,
    };
  }

  if (status === 'healthy') {
    return { status, message: 'All tracked backend services are healthy.' };
  }

  if (status === 'degraded') {
    return { status, message: 'At least one backend service is degraded.' };
  }

  if (status === 'unhealthy') {
    return { status, message: 'At least one backend service is unavailable.' };
  }

  return { status: 'unknown', message: 'Health status has not been resolved yet.' };
};

const useRuntimeStore = create<RuntimeStore>((set, get) => ({
  ...initialState,
  connect: () => {
    if (runtimeSocket) {
      runtimeSocket.disconnect();
    }

    set({ connectionState: 'connecting', runtimeState: 'reconnecting', errorMessage: null, ...updateLastEvent('connecting') });

    runtimeSocket = createRuntimeSocketClient({
      url: get().websocketUrl,
      handlers: {
        onOpen: () => {
          set({ connectionState: 'connected', runtimeState: 'idle', errorMessage: null, ...updateLastEvent('websocket-open') });
        },
        onClose: () => {
          set({ connectionState: 'reconnecting', runtimeState: 'reconnecting', ...updateLastEvent('websocket-close') });
        },
        onError: () => {
          set({ connectionState: 'reconnecting', runtimeState: 'reconnecting', errorMessage: 'Runtime websocket reported an error', ...updateLastEvent('websocket-error') });
        },
        onEvent: (event: RuntimeEventEnvelope) => {
          get().recordRuntimeEvent(event);
        },
      },
    });

    runtimeSocket.connect();
  },
  disconnect: () => {
    runtimeSocket?.disconnect();
    runtimeSocket = null;
    set({ connectionState: 'disconnected', runtimeState: 'disconnected', ...updateLastEvent('disconnected') });
  },
  refreshHealth: async () => {
    try {
      const health = await fetchBackendHealth();
      const summary = summarizeBackendHealth(health);
      const backendHealth = summary.status;
      set({
        backendHealth,
        backendHealthMessage: summary.message,
        errorMessage: null,
        diagnostics: mergeDiagnostics(get().diagnostics, {
          id: createEntryId('health'),
          label: 'backend',
          value: `${backendHealth}${summary.message ? ` - ${summary.message}` : ''}`,
          timestamp: Date.now(),
        }),
        ...updateLastEvent('health-refresh'),
      });
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : 'Failed to fetch backend health';
      set({
        backendHealth: 'unhealthy',
        backendHealthMessage: errorMessage,
        errorMessage,
        ...updateLastEvent('health-error'),
      });
    }
  },
  recordRuntimeEvent: (event: RuntimeEventEnvelope) => {
    const payload = event.payload;

    if (event.type === 'runtime.state') {
      const nextState = typeof payload.state === 'string' ? (payload.state as RuntimeState) : get().runtimeState;
      set({ runtimeState: nextState, connectionState: nextState === 'reconnecting' ? 'reconnecting' : get().connectionState, ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'runtime_state_changed') {
      const nextState = typeof payload.state === 'string' ? (payload.state as RuntimeState) : get().runtimeState;
      set({ runtimeState: nextState, connectionState: nextState === 'reconnecting' ? 'reconnecting' : get().connectionState, ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'runtime.connection') {
      const nextState = typeof payload.state === 'string' ? (payload.state as ConnectionState) : 'connected';
      set({ connectionState: nextState, runtimeState: nextState === 'connected' ? 'idle' : get().runtimeState, ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'websocket_connected') {
      const backendHealth = typeof payload.backend_health === 'string' ? payload.backend_health : get().backendHealth;
      const backendHealthMessage = typeof payload.backend_health_message === 'string'
        ? payload.backend_health_message
        : get().backendHealthMessage;
      set({
        connectionState: 'connected',
        backendHealth: backendHealth === 'healthy' || backendHealth === 'degraded' || backendHealth === 'unhealthy' ? backendHealth : get().backendHealth,
        backendHealthMessage,
        errorMessage: null,
        ...updateLastEvent(event.type),
      });
      return;
    }

    if (event.type === 'websocket_disconnected') {
      set({ connectionState: 'reconnecting', runtimeState: get().runtimeState === 'speaking' ? 'reconnecting' : get().runtimeState, ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'transcript.partial') {
      const nextText = typeof payload.text === 'string' ? payload.text : get().transcriptDraft;
      set({ transcriptDraft: nextText, runtimeState: 'transcribing', ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'transcript_partial') {
      const nextText = typeof payload.text === 'string' ? payload.text : get().transcriptDraft;
      set({ transcriptDraft: nextText, runtimeState: 'transcribing', ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'transcript.final') {
      const nextText = typeof payload.text === 'string' ? payload.text : get().transcriptDraft;
      const role = typeof payload.role === 'string' ? (payload.role as TranscriptEntry['role']) : 'user';
      get().commitTranscriptEntry({ role, text: nextText, final: true, streaming: false, createdAt: Date.now() });
      set({ transcriptDraft: '', runtimeState: 'thinking', ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'transcript_final') {
      const nextText = typeof payload.text === 'string' ? payload.text : get().transcriptDraft;
      const role = typeof payload.role === 'string' ? (payload.role as TranscriptEntry['role']) : 'user';
      get().commitTranscriptEntry({ role, text: nextText, final: true, streaming: false, createdAt: Date.now() });
      set({ transcriptDraft: '', runtimeState: 'thinking', ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'assistant.delta') {
      const delta = typeof payload.text === 'string' ? payload.text : '';
      if (!delta) return;
      set((state: RuntimeStore) => ({
        assistantTokens: [...state.assistantTokens, delta],
        runtimeState: 'responding',
        ...updateLastEvent(event.type),
      }));
      return;
    }

    if (event.type === 'assistant_token') {
      const delta = typeof payload.text === 'string' ? payload.text : '';
      if (!delta) return; // Skip empty tokens
      set((state: RuntimeStore) => ({
        assistantTokens: [...state.assistantTokens, delta],
        runtimeState: 'responding',
        ...updateLastEvent(event.type),
      }));
      return;
    }

    if (event.type === 'assistant.final') {
      const finalText = typeof payload.text === 'string' ? payload.text : get().assistantTokens.join('');
      if (finalText) {
        set((state: RuntimeStore) => ({
          assistantStreams: mergeAssistantStreams(state.assistantStreams, {
            id: createEntryId('assistant'),
            text: finalText,
            createdAt: Date.now(),
            streaming: false,
            final: true,
          }),
          assistantTokens: [],
          runtimeState: 'speaking',
          ...updateLastEvent(event.type),
        }));
      }
      return;
    }

    if (event.type === 'assistant_response_completed') {
      const finalText = typeof payload.text === 'string' ? payload.text : get().assistantTokens.join('');
      const playbackCompleted = typeof payload.playback_completed === 'boolean' ? payload.playback_completed : false;
      set((state: RuntimeStore) => {
        if (!finalText.trim()) {
          return { assistantTokens: [], runtimeState: playbackCompleted ? 'speaking' : 'idle', ...updateLastEvent(event.type) };
        }

        return {
          assistantStreams: mergeAssistantStreams(state.assistantStreams, {
            id: createEntryId('assistant'),
            text: finalText,
            createdAt: Date.now(),
            streaming: false,
            final: true,
          }),
          assistantTokens: [],
          runtimeState: playbackCompleted ? 'speaking' : 'idle',
          ...updateLastEvent(event.type),
        };
      });
      return;
    }

    if (event.type === 'speaking_started') {
      set({ runtimeState: 'speaking', ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'speaking_finished') {
      set({ runtimeState: 'idle', ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'listening_started') {
      set({ runtimeState: 'listening', ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'listening_finished') {
      set({ runtimeState: 'transcribing', ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'interruption_triggered') {
      const message = typeof payload.reason === 'string' ? payload.reason : 'Interruption triggered';
      set({ runtimeState: 'interrupted', errorMessage: message, ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'runtime_error') {
      const message = typeof payload.message === 'string' ? payload.message : 'Runtime error';
      set({ errorMessage: message, runtimeState: 'reconnecting', ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'interruption.started') {
      set({ runtimeState: 'interrupted', errorMessage: null, ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'interruption.cleared') {
      set({ runtimeState: 'idle', ...updateLastEvent(event.type) });
      return;
    }

    if (event.type === 'diagnostic' || event.type === 'log') {
      const label = typeof payload.label === 'string' ? payload.label : event.type;
      const value = typeof payload.message === 'string'
        ? payload.message
        : typeof payload.value === 'string'
          ? payload.value
          : JSON.stringify(payload);
      get().addDiagnostic({ label, value, timestamp: Date.now() });
      return;
    }

    set({ ...updateLastEvent(event.type) });
  },
  setRuntimeState: (runtimeState: RuntimeState) => set({ runtimeState, ...updateLastEvent(`state:${runtimeState}`) }),
  setConnectionState: (connectionState: ConnectionState) => set({ connectionState, ...updateLastEvent(`connection:${connectionState}`) }),
  setErrorMessage: (errorMessage: string | null) => set({ errorMessage, ...updateLastEvent(errorMessage ? 'error-set' : 'error-cleared') }),
  appendTranscriptDraft: (text: string) => set({ transcriptDraft: text, runtimeState: 'transcribing', ...updateLastEvent('transcript-draft') }),
  commitTranscriptEntry: (entry: Omit<TranscriptEntry, 'id' | 'createdAt'> & { createdAt?: number }) => set((state: RuntimeStore) => ({
    transcriptEntries: mergeTranscripts(state.transcriptEntries, {
      id: createEntryId('turn'),
      createdAt: entry.createdAt ?? Date.now(),
      role: entry.role,
      text: entry.text,
      final: entry.final,
      streaming: entry.streaming,
    }),
    transcriptDraft: '',
    ...updateLastEvent('transcript-commit'),
  })),
  appendAssistantToken: (text: string) => set((state: RuntimeStore) => ({
    assistantTokens: text ? [...state.assistantTokens, text] : state.assistantTokens,
    runtimeState: 'responding',
    ...updateLastEvent('assistant-token'),
  })),
  commitAssistantStream: () => set((state: RuntimeStore) => {
    const finalText = state.assistantTokens.join('');
    if (!finalText.trim()) {
      return { ...updateLastEvent('assistant-empty') };
    }

    return {
      assistantStreams: mergeAssistantStreams(state.assistantStreams, {
        id: createEntryId('assistant'),
        text: finalText,
        createdAt: Date.now(),
        streaming: false,
        final: true,
      }),
      assistantTokens: [],
      ...updateLastEvent('assistant-commit'),
    };
  }),
  addDiagnostic: (entry: Omit<DiagnosticEntry, 'id' | 'timestamp'> & { timestamp?: number }) => set((state: RuntimeStore) => ({
    diagnostics: mergeDiagnostics(state.diagnostics, {
      id: createEntryId('diag'),
      label: entry.label,
      value: entry.value,
      timestamp: entry.timestamp ?? Date.now(),
    }),
    ...updateLastEvent(`diagnostic:${entry.label}`),
  })),
  clearConversation: () => set({
    transcriptDraft: '',
    assistantTokens: [],
    transcriptEntries: [],
    assistantStreams: [],
    errorMessage: null,
    ...updateLastEvent('conversation-cleared'),
  }),
}));

export { useRuntimeStore };
export type { RuntimeStore };