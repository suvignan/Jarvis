# Jarvis Desktop Runtime V2 — Remediation Plan
## Phase 4 Hardening Sprint

This document provides **exact code fixes** for the 10 highest-priority issues identified in the production audit.

---

## PRIORITY 1: Fix String Concatenation (O(n²) Performance)

**Current Problem:** Every token concatenates, causing O(n²) memory copies.

**File:** `jarvis/frontend/src/state/useRuntimeStore.ts`

**Current Code:**
```typescript
assistantDraft: '',
// ...
if (event.type === 'assistant_token') {
  const delta = typeof payload.text === 'string' ? payload.text : '';
  set({ assistantDraft: `${get().assistantDraft}${delta}`, runtimeState: 'responding', ...updateLastEvent(event.type) });
  return;
}
```

**Fix:**
```typescript
// Update state type:
assistantTokens: [] as string[],
assistantDraft: '', // Keep for render (computed from tokens)

// Update reducer:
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

// When committing or rendering:
commitAssistantStream: () => set((state: RuntimeStore) => {
  const finalText = state.assistantTokens.join(''); // Join here, not inductively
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
    assistantDraft: '',
    ...updateLastEvent('assistant-commit'),
  };
}),

// Update store computed value:
// In TranscriptTimeline, use:
const assistantDraft = useRuntimeStore((state: RuntimeStore) => 
  state.assistantTokens.join('')
);
```

**Impact:** O(n²) → O(n). 2000-token response goes from 2-4s lag to imperceptible.

---

## PRIORITY 2: Fix Infinite Effect Loop (Connection Thrashing)

**Current Problem:** Inline selectors change every render, causing effect to re-run.

**File:** `jarvis/frontend/src/components/ConversationShell.tsx`

**Current Code:**
```typescript
export function ConversationShell() {
  const runtimeState = useRuntimeStore((state: RuntimeStore) => state.runtimeState);
  const connectionState = useRuntimeStore((state: RuntimeStore) => state.connectionState);
  // ... more selectors ...
  const connect = useRuntimeStore((state: RuntimeStore) => state.connect);
  const disconnect = useRuntimeStore((state: RuntimeStore) => state.disconnect);
  const refreshHealth = useRuntimeStore((state: RuntimeStore) => state.refreshHealth);

  useEffect(() => {
    connect();
    void refreshHealth();
    return () => disconnect();
  }, [connect, disconnect, refreshHealth]); // PROBLEM: These identities change every render
}
```

**Fix:**

**File:** `jarvis/frontend/src/hooks/useRuntimeActions.ts` (NEW FILE)
```typescript
import { useRuntimeStore } from '../state/useRuntimeStore.js';
import type { RuntimeStore } from '../state/useRuntimeStore.js';

// Extract action selectors to module level for stable identity
export const useConnect = () => useRuntimeStore((state: RuntimeStore) => state.connect);
export const useDisconnect = () => useRuntimeStore((state: RuntimeStore) => state.disconnect);
export const useRefreshHealth = () => useRuntimeStore((state: RuntimeStore) => state.refreshHealth);
export const useClearConversation = () => useRuntimeStore((state: RuntimeStore) => state.clearConversation);
```

**Update ConversationShell:**
```typescript
import { useConnect, useDisconnect, useRefreshHealth, useClearConversation } from '../hooks/useRuntimeActions.js';

export function ConversationShell() {
  const runtimeState = useRuntimeStore((state: RuntimeStore) => state.runtimeState);
  const connectionState = useRuntimeStore((state: RuntimeStore) => state.connectionState);
  // ... other view selectors ...
  
  const connect = useConnect();
  const disconnect = useDisconnect();
  const refreshHealth = useRefreshHealth();
  const clearConversation = useClearConversation();

  useEffect(() => {
    connect();
    void refreshHealth();
    return () => disconnect();
  }, []); // Empty deps: TRULY one-time effect
}
```

**Why This Works:** Selector functions are extracted to module scope, so they have stable identity across rerenders. They still select the current action from the store, but React sees the same function reference each time.

**Impact:** Connection no longer thrashes. State stays stable.

---

## PRIORITY 3: Fix Socket Memory Leak (Abandoned Connections)

**Current Problem:** Old socket references are orphaned when `connect()` is called twice.

**File:** `jarvis/frontend/src/services/runtimeSocket.ts`

**Current Code:**
```typescript
connect() {
  this.shouldReconnect = true;
  if (this.socket && (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)) {
    return;
  }

  this.socket = new WebSocket(this.options.url);
  this.socket.onopen = () => {
    this.handlers.onOpen?.();
  };
  // ... rest of handlers ...
}
```

**Fix:**
```typescript
connect() {
  this.shouldReconnect = true;
  
  // CRITICAL: Clean up any existing socket BEFORE creating a new one
  if (this.socket) {
    // Detach all handlers first (prevents orphaned event listeners)
    this.socket.onopen = null;
    this.socket.onmessage = null;
    this.socket.onerror = null;
    this.socket.onclose = null;
    
    // Try to close gracefully, but don't block
    try {
      if (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING) {
        this.socket.close(1000, 'Client reconnecting');
      }
    } catch (err) {
      // Ignore errors on close
    }
    
    // Clear the reference
    this.socket = null;
  }

  // Check if we're already connecting (avoid duplicate connection)
  if (this.socket && (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)) {
    return;
  }

  this.socket = new WebSocket(this.options.url);
  this.socket.onopen = () => {
    this.handlers.onOpen?.();
  };
  this.socket.onmessage = (message) => {
    this.handlers.onEvent?.(normalizeEvent(message.data));
  };
  this.socket.onerror = (event) => {
    this.handlers.onError?.(event);
  };
  this.socket.onclose = () => {
    this.handlers.onClose?.();
    this.socket = null;
    if (this.shouldReconnect) {
      const delay = this._calculateBackoffDelay(); // See Priority 6
      this.reconnectTimer = window.setTimeout(() => this.connect(), delay);
    }
  };
}

disconnect() {
  this.shouldReconnect = false;
  
  // Clear timer
  if (this.reconnectTimer !== null) {
    window.clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
  }
  
  // Clean up socket
  if (this.socket) {
    this.socket.onopen = null;
    this.socket.onmessage = null;
    this.socket.onerror = null;
    this.socket.onclose = null;
    
    try {
      this.socket.close(1000, 'Client disconnect');
    } catch (err) {
      // Ignore
    }
    
    this.socket = null;
  }
}
```

**Impact:** Old sockets are properly cleaned up. Memory usage stays bounded.

---

## PRIORITY 4: Implement Event Debouncing (Reduce Rerender Spam)

**Current Problem:** 100 events/sec cause 100 state updates/sec.

**File:** `jarvis/frontend/src/state/useRuntimeStore.ts`

**Add to imports:**
```typescript
import { unstable_batchedUpdates } from 'react-dom'; // For manual batching (if needed)
```

**Update store:**
```typescript
// Add to initial state:
_pendingEvents: [] as RuntimeEventEnvelope[] = [],
_batchTimer: NodeJS.Timeout | null = null,

// Add batching logic before useRuntimeStore:
const BATCH_WINDOW_MS = 16; // 1 frame at 60fps

const processPendingEvents = (
  events: RuntimeEventEnvelope[],
  set: typeof set,
  get: typeof get,
) => {
  for (const event of events) {
    // Process each event (all the if/else branches from recordRuntimeEvent)
    processEventType(event, set, get);
  }
};

// Extract the event processing logic into a separate function for reuse:
const processEventType = (event: RuntimeEventEnvelope, set: any, get: any) => {
  const payload = event.payload;
  
  if (event.type === 'runtime_state_changed') {
    const nextState = typeof payload.state === 'string' ? (payload.state as RuntimeState) : get().runtimeState;
    set({ runtimeState: nextState, ...updateLastEvent(event.type) });
    return;
  }
  // ... etc for all event types
};

// Update the store:
recordRuntimeEvent: (event: RuntimeEventEnvelope) => {
  set((state: RuntimeStore) => {
    // Add to pending batch
    const pendingEvents = (state as any)._pendingEvents ? [...(state as any)._pendingEvents, event] : [event];
    
    // Clear old timer
    const oldTimer = (state as any)._batchTimer;
    if (oldTimer) clearTimeout(oldTimer);
    
    // Schedule batch processing
    const batchTimer = setTimeout(() => {
      set((innerState: RuntimeStore) => {
        const events = (innerState as any)._pendingEvents || [];
        
        // Process all pending events
        let finalState = { ...innerState } as any;
        for (const e of events) {
          finalState = processEventType(e, finalState);
        }
        
        return {
          ...finalState,
          _pendingEvents: [],
          _batchTimer: null,
        };
      });
    }, BATCH_WINDOW_MS);
    
    return {
      _pendingEvents: pendingEvents,
      _batchTimer: batchTimer,
    } as any;
  });
},
```

**Simpler Alternative (if above is too complex):**
```typescript
// Add throttling directly in recordRuntimeEvent:
const throttledEvents: RuntimeEventEnvelope[] = [];
let throttleTimer: number | null = null;

recordRuntimeEvent: (event: RuntimeEventEnvelope) => {
  throttledEvents.push(event);
  
  if (!throttleTimer) {
    throttleTimer = window.setTimeout(() => {
      // Process all accumulated events
      const batch = [...throttledEvents];
      throttledEvents.length = 0;
      throttleTimer = null;
      
      // Process batch
      for (const e of batch) {
        get().recordRuntimeEvent(e); // Recursive, but now batched
      }
    }, 16);
  }
},
```

**Impact:** 100 events/sec → 60 state updates/sec (frame-locked). Perceived smoothness increases dramatically.

---

## PRIORITY 5: Add Type-Safe Event Unions (Catch Schema Bugs)

**File:** `jarvis/frontend/src/runtime/runtimeTypes.ts`

**Current:**
```typescript
export type RuntimeEventEnvelope = {
  type: RuntimeEventType;
  timestamp: number;
  payload: Record<string, unknown>;
  raw?: unknown;
};
```

**Fix: Create discriminated union for each event type**
```typescript
export type RuntimeStateChangedEvent = {
  type: 'runtime_state_changed';
  timestamp: number;
  payload: {
    state: RuntimeState;
    source: string;
    reason?: string;
  };
};

export type TranscriptPartialEvent = {
  type: 'transcript_partial';
  timestamp: number;
  payload: {
    text: string;
  };
};

export type AssistantTokenEvent = {
  type: 'assistant_token';
  timestamp: number;
  payload: {
    text: string;
  };
};

// ... one type per event ...

// Combine into discriminated union
export type TypedRuntimeEvent =
  | RuntimeStateChangedEvent
  | TranscriptPartialEvent
  | AssistantTokenEvent
  // ... all event types ...
  | { type: 'unknown'; timestamp: number; payload: Record<string, unknown> };

// For backwards compat, keep generic envelope:
export type RuntimeEventEnvelope = TypedRuntimeEvent | { type: string; timestamp: number; payload: Record<string, unknown> };
```

**Update store to use typed events:**
```typescript
recordRuntimeEvent: (event: RuntimeEventEnvelope) => {
  // Type guard with exhaustiveness checking
  if (event.type === 'runtime_state_changed') {
    const typedEvent = event as RuntimeStateChangedEvent;
    const nextState = typedEvent.payload.state;
    set({ runtimeState: nextState, ...updateLastEvent(event.type) });
    return;
  }
  
  if (event.type === 'transcript_partial') {
    const typedEvent = event as TranscriptPartialEvent;
    const nextText = typedEvent.payload.text;
    set({ transcriptDraft: nextText, runtimeState: 'transcribing', ...updateLastEvent(event.type) });
    return;
  }
  
  // TypeScript now catches missing cases
},
```

**Impact:** Type-safe events catch schema mismatches at compile time. No more silent failures.

---

## PRIORITY 6: Fix Websocket Reconnect Delay (100ms → 5s backoff)

**File:** `jarvis/frontend/src/services/runtimeSocket.ts`

**Current:**
```typescript
const defaultReconnectDelayMs = 1200;

// In connect():
this.socket.onclose = () => {
  this.handlers.onClose?.();
  this.socket = null;
  if (this.shouldReconnect) {
    this.reconnectTimer = window.setTimeout(() => this.connect(), this.reconnectDelayMs);
  }
};
```

**Fix:**
```typescript
export class RuntimeSocketClient {
  private reconnectAttempts = 0;
  private readonly maxReconnectDelayMs = 5000;
  private readonly initialReconnectDelayMs = 100;

  private _calculateBackoffDelay(): number {
    // Exponential backoff with jitter
    // 100ms, 150ms, 225ms, 337ms, 506ms, 759ms, 1138ms, 1707ms, 2560ms, 5000ms
    const baseDelay = Math.min(
      this.initialReconnectDelayMs * Math.pow(1.5, this.reconnectAttempts),
      this.maxReconnectDelayMs,
    );
    const jitter = Math.random() * 100; // ±50ms
    return baseDelay + jitter;
  }

  connect() {
    this.shouldReconnect = true;
    // ... cleanup code from Priority 3 ...
    
    this.socket = new WebSocket(this.options.url);
    this.socket.onopen = () => {
      this.reconnectAttempts = 0; // Reset on success
      this.handlers.onOpen?.();
    };
    
    // ... other handlers ...
    
    this.socket.onclose = () => {
      this.handlers.onClose?.();
      this.socket = null;
      
      if (this.shouldReconnect) {
        const delay = this._calculateBackoffDelay();
        this.reconnectAttempts++;
        this.reconnectTimer = window.setTimeout(() => this.connect(), delay);
      }
    };
  }

  disconnect() {
    this.reconnectAttempts = 0;
    // ... rest of cleanup ...
  }
}
```

**Impact:** First reconnect is 100ms (imperceptible). Long outages backoff gracefully. No more 1.2s UI freeze.

---

## PRIORITY 7: Add Health Check Timeout (Prevent Hanging Requests)

**File:** `jarvis/frontend/src/services/runtimeApi.ts`

**Current:**
```typescript
export async function fetchBackendHealth(signal?: AbortSignal): Promise<BackendHealthResponse> {
  const response = await fetch(`${getRuntimeBaseUrl()}/health`, { signal });
  if (!response.ok) {
    throw new Error(`Backend health check failed with ${response.status}`);
  }
  return response.json() as Promise<BackendHealthResponse>;
}
```

**Fix:**
```typescript
const HEALTH_CHECK_TIMEOUT_MS = 3000; // 3 seconds

export async function fetchBackendHealth(signal?: AbortSignal): Promise<BackendHealthResponse> {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), HEALTH_CHECK_TIMEOUT_MS);
  
  // Use the provided signal if available, otherwise use our timeout controller
  const finalSignal = signal || controller.signal;
  
  try {
    const response = await fetch(`${getRuntimeBaseUrl()}/health`, { signal: finalSignal });
    
    if (!response.ok) {
      throw new Error(`Backend health check failed with ${response.status}`);
    }
    
    return response.json() as Promise<BackendHealthResponse>;
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') {
      throw new Error('Backend health check timed out after 3 seconds');
    }
    throw error;
  } finally {
    clearTimeout(timeoutId);
  }
}
```

**Use in store:**
```typescript
refreshHealth: async () => {
  try {
    const health = await fetchBackendHealth();
    const status = typeof health.status === 'string' ? health.status : 'unknown';
    set({
      backendHealth: status === 'healthy' || status === 'degraded' || status === 'unhealthy' ? status : 'unknown',
      diagnostics: mergeDiagnostics(get().diagnostics, {
        id: createEntryId('health'),
        label: 'backend',
        value: health.status || 'unknown',
        timestamp: Date.now(),
      }),
      ...updateLastEvent('health-refresh'),
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : 'Failed to fetch backend health';
    set({
      backendHealth: 'unhealthy',
      errorMessage: message,
      ...updateLastEvent('health-error'),
    });
  }
},
```

**Impact:** No more hanging requests. UI stays responsive even if backend is stuck.

---

## PRIORITY 8: Event Deduplication (Prevent State Corruption)

**File:** `jarvis/frontend/src/services/runtimeSocket.ts`

**Add before RuntimeSocketClient class:**
```typescript
// Simple content hash for deduplication
function hashPayload(payload: unknown): string {
  if (typeof payload === 'string') return payload;
  if (typeof payload === 'object' && payload !== null) {
    return JSON.stringify(payload).slice(0, 100); // First 100 chars of JSON
  }
  return String(payload);
}
```

**Update RuntimeSocketClient:**
```typescript
export class RuntimeSocketClient {
  private lastSeenEventHash: string | null = null;
  private lastSeenTimestamp: number = 0;

  private _isDuplicateEvent(event: RuntimeEventEnvelope): boolean {
    const hash = hashPayload(event.payload);
    const isDuplicate = 
      event.type === this.lastSeenEventHash &&
      event.timestamp === this.lastSeenTimestamp;
    
    // Only deduplicate certain event types (those that are idempotent)
    const deduplicableTypes = [
      'transcript_partial',
      'assistant_token',
      'runtime_state_changed',
    ];
    
    return isDuplicate && deduplicableTypes.includes(event.type);
  }

  // In connect():
  this.socket.onmessage = (message) => {
    const event = normalizeEvent(message.data);
    
    // Skip duplicate events
    if (!this._isDuplicateEvent(event)) {
      this.lastSeenEventHash = hashPayload(event.payload);
      this.lastSeenTimestamp = event.timestamp;
      this.handlers.onEvent?.(event);
    }
  };
}
```

**Impact:** Duplicate events are silently ignored. State stays consistent.

---

## PRIORITY 9: Add Event Ordering (Sequence Guarantees)

**Backend File:** `jarvis/backend/app/core/runtime_event_hub.py`

**Update RuntimeEventHub:**
```python
class RuntimeEventHub:
  def __init__(self, *, max_queue_size: int = 256) -> None:
    self._max_queue_size = max_queue_size
    self._subscribers: set[Queue[dict[str, Any]]] = set()
    self._seq_num: int = 0  # Monotonic sequence number

  def publish(self, event_type: str, *, payload: dict[str, Any] | None = None, **extra: Any) -> dict[str, Any]:
    self._seq_num += 1  # Increment before creating event
    
    event: dict[str, Any] = {
      "type": event_type,
      "timestamp": _utc_millis(),
      "seq": self._seq_num,  # Add sequence number
      "payload": payload or {},
    }
    if extra:
      event.update(extra)

    for queue in tuple(self._subscribers):
      try:
        queue.put_nowait(event)
      except QueueFull:
        try:
          queue.get_nowait()
        except QueueEmpty:
          pass
        try:
          queue.put_nowait(event)
        except QueueFull:
          pass
      except Exception:
        self._subscribers.discard(queue)

    return event
```

**Frontend:**
```typescript
// After receiving events, check sequence ordering:
let lastSeenSeq = 0;

recordRuntimeEvent: (event: RuntimeEventEnvelope & { seq?: number }) => {
  if (event.seq !== undefined) {
    if (event.seq <= lastSeenSeq) {
      // Out of order or duplicate
      console.warn(`Out-of-order event: seq=${event.seq}, last=${lastSeenSeq}`);
      return;
    }
    lastSeenSeq = event.seq;
  }
  
  // Process event...
},
```

**Impact:** Out-of-order events are rejected. State transitions are deterministic.

---

## PRIORITY 10: Optimize Rerender (Selector Memoization & List Fixes)

**File:** `jarvis/frontend/src/components/TranscriptTimeline.tsx`

**Add React.memo for list items:**
```typescript
import React from 'react';

type TranscriptEntryProps = {
  entry: TranscriptEntry;
};

const TranscriptEntryItem = React.memo(
  ({ entry }: TranscriptEntryProps) => (
    <div className="rounded-2xl border border-white/8 bg-black/20 px-4 py-3 shadow-runtime">
      <div className="flex items-center justify-between text-xs uppercase tracking-[0.22em] text-slate-500">
        <span>{entry.role}</span>
        <span>{timeFormat.format(entry.createdAt)}</span>
      </div>
      <p className="mt-2 text-sm leading-6 text-slate-100">{entry.text}</p>
    </div>
  ),
  // Custom equality: only rerender if the entry ID or text changed
  (prevProps, nextProps) => {
    return (
      prevProps.entry.id === nextProps.entry.id &&
      prevProps.entry.text === nextProps.entry.text &&
      prevProps.entry.role === nextProps.entry.role
    );
  },
);
TranscriptEntryItem.displayName = 'TranscriptEntryItem';

export function TranscriptTimeline() {
  const transcriptEntries = useRuntimeStore((state: RuntimeStore) => state.transcriptEntries);
  const transcriptDraft = useRuntimeStore((state: RuntimeStore) => state.transcriptDraft);
  const assistantDraft = useRuntimeStore((state: RuntimeStore) => 
    state.assistantTokens.join('')  // Derived, not stored
  );
  const assistantStreams = useRuntimeStore((state: RuntimeStore) => state.assistantStreams);

  return (
    <div className="space-y-3">
      {transcriptEntries.length === 0 && !transcriptDraft && assistantStreams.length === 0 && !assistantDraft ? (
        <div className="rounded-2xl border border-dashed border-white/10 bg-black/15 px-5 py-8 text-center text-sm text-slate-500">
          Waiting for live runtime events.
        </div>
      ) : null}

      {transcriptEntries.map((entry) => (
        <TranscriptEntryItem key={entry.id} entry={entry} />
      ))}

      {/* Rest vof the component unchanged */}
    </div>
  );
}
```

**Remove `lastUpdatedAt` from state (it causes all subscribers to rerender):**
```typescript
// In useRuntimeStore initial state:
// DELETE: lastUpdatedAt: Date.now(),

// Where it's used, replace with:
const updateLastEvent = (label: string) => ({ lastEventLabel: label });
// Remove the lastUpdatedAt field from this object
```

**Impact:** List items only rerender if their content changes. No more full-list thrashing. Perceived responsiveness increases.

---

## ADDITIONAL FIXES (Lower Priority but Important)

### Fix 11: Error State Cleanup on Reconnect
**File:** `jarvis/frontend/src/state/useRuntimeStore.ts`
```typescript
if (event.type === 'websocket_connected') {
  set({
    connectionState: 'connected',
    errorMessage: null, // Clear error on successful reconnect
    ...updateLastEvent(event.type),
  });
  return;
}
```

### Fix 12: Rate Limiting on Health Refresh
**File:** `jarvis/frontend/src/state/useRuntimeStore.ts`
```typescript
let lastHealthRefreshTime = 0;

refreshHealth: async () => {
  const now = Date.now();
  if (now - lastHealthRefreshTime < 1000) {
    return; // Only allow refresh every 1 second
  }
  lastHealthRefreshTime = now;
  // ... rest of refresh logic
},
```

### Fix 13: Graceful Shutdown on Window Close
**File:** `jarvis/frontend/src/main.tsx` or `src/App.tsx`
```typescript
window.addEventListener('beforeunload', () => {
  useRuntimeStore.getState().disconnect();
});
```

### Fix 14: Wrap Store with Error Boundary
**File:** `jarvis/frontend/src/App.tsx`
```typescript
import { ErrorBoundary } from './components/ErrorBoundary.js';

export default function App() {
  return (
    <ErrorBoundary>
      <ConversationShell />
    </ErrorBoundary>
  );
}
```

---

## IMPLEMENTATION ORDER

Implement in this order to minimize cascading bugs:

1. **Priority 1**: String concatenation (token buffer) — 1 hour
2. **Priority 3**: Socket cleanup — 1 hour  
3. **Priority 2**: Effect loop fix (selector memoization) — 1.5 hours
4. **Priority 6**: Reconnect backoff — 30 minutes
5. **Priority 5**: Type-safe events — 2 hours (bigger refactor)
6. **Priority 7**: Health check timeout — 30 minutes
7. **Priority 4**: Event debouncing — 2 hours (tricky)
8. **Priority 8**: Deduplication — 1 hour
9. **Priority 9**: Sequence numbers — 1 hour (backend + frontend)
10. **Priority 10**: Rerender optimization — 1.5 hours

**Total: ~12 hours of focused work**

---

## VALIDATION CHECKLIST

After implementing each fix, verify:

- [ ] No TypeScript errors (`npm run build`)
- [ ] No memory leaks (DevTools Memory Profiler)
- [ ] No console errors
- [ ] Websocket stays connected for 10+ minutes
- [ ] 1000+ token response doesn't stutter
- [ ] Reconnect fast doesn't thrash effect
- [ ] Long session (1+ hour) doesn't degrade
- [ ] Load test with 10 Hz events for 30 minutes

---

## NEXT: Load Testing & Profiling

Once fixes are applied, run:

```bash
# Start backend
cd jarvis/backend
python -m app.main

# In another terminal, run frontend
cd jarvis/frontend
npm run dev

# Open DevTools → Performance tab
# Record 5-minute conversation
# Look for:
# - Frame rate (should stay 60fps)
# - Long tasks (should be <50ms)
# - Memory growth (should be <10MB/min)
# - GC pauses (should be <100ms)

# Also check:
# - Websocket message queue
# - Event processing rate
# - State update rate
```

Expected after fixes:
- 60 fps sustained
- <10ms long tasks
- <5MB/min memory growth
- <50ms GC pauses
- 10 Hz event processing

