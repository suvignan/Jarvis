# Diagnostics Components — Realtime Observability Panel

This directory contains the redesigned, premium observability panel for Jarvis V2 runtime monitoring.

## Components

### `StatusOverviewCards.tsx`
Compact 4-card status overview showing Runtime, Backend, WebSocket, and Latency.
- **Props:** RuntimeState, ConnectionState, Backend Health, LastUpdatedAt
- **Memoized:** Yes (pure component)
- **Re-renders:** Only when status values change
- **Performance:** O(1) render time

### `RuntimeEventTimeline.tsx`
Scrollable event timeline with automatic categorization and color coding.
- **Props:** Diagnostics array
- **Categories:** system, pipeline, connection, error
- **Memoized:** Yes (with useMemo for categorization)
- **Max Height:** 400px scrollable
- **Performance:** O(n) but memoized categorization

### `PipelineFlowVisualization.tsx`
Visual representation of the runtime pipeline with active stage glow.
- **Pipeline:** MIC → STT → LLM → TTS → PLAYBACK
- **Active Stage:** Glows cyan with animation
- **Processed Stages:** Show emerald accent
- **Memoized:** Yes
- **Performance:** O(1) render time

### `AdvancedLogsSection.tsx`
Collapsible section for connection details and raw diagnostics.
- **Collapsed:** Minimal UI footprint
- **Expanded:** Shows WebSocket, Backend URL, recent diagnostics
- **State:** Local useState for expand/collapse
- **Content:** Technical, monospace formatted
- **Performance:** O(1) when collapsed, O(3) when expanded (shows first 3 diagnostics)

### `ObservabilityPanel.tsx`
Main wrapper orchestrating all diagnostic elements into a cohesive layout.
- **Props:** All runtime store fields needed by children
- **Layout:** Vertical flex layout with fixed header/footer
- **Children:** StatusOverviewCards, PipelineFlowVisualization, RuntimeEventTimeline, AdvancedLogsSection
- **Memoized:** Yes
- **Performance:** O(1) wrapper overhead

## Layout Structure

```
┌─────────────────────────────────────────┐
│  Realtime Observability         [Header]│
│  Live runtime diagnostics & telemetry   │
└─────────────────────────────────────────┘

┌──────────┬──────────┬──────────┬────────┐
│ Runtime  │ Backend  │ WebSocket│Latency │  ← StatusOverviewCards
├──────────┴──────────┴──────────┴────────┤
│ Backend: healthy                        │  ← Health Message (conditional)
├─────────────────────────────────────────┤
│ Pipeline: MIC → STT → LLM → TTS → [PB] │  ← PipelineFlowVisualization
│           Status: Currently thinking    │
├─────────────────────────────────────────┤
│ [16:22:07] Whisper initialized          │
│ [16:22:09] Voice turn started           │  ← RuntimeEventTimeline
│ [16:22:11] LLM response streamed        │    (scrollable, max 8 entries)
│ [16:22:13] TTS playback completed       │
├─────────────────────────────────────────┤
│ ▼ Advanced Logs (collapsed/expanded)    │  ← AdvancedLogsSection
│   WebSocket: ws://127.0.0.1:8002/api/ws│
│   Status: connected                     │
└─────────────────────────────────────────┘
```

## Data Flow

```
Zustand Store (useRuntimeStore)
    ↓
JarvisWorkspace.tsx
    ↓
DiagnosticsFullScreen.tsx
    ↓
ObservabilityPanel.tsx
    ├── StatusOverviewCards (memoized)
    ├── PipelineFlowVisualization (memoized)
    ├── RuntimeEventTimeline (memoized)
    └── AdvancedLogsSection (memoized)
```

## Performance Characteristics

| Component | Re-render Trigger | Complexity | Notes |
|-----------|-------------------|-----------|-------|
| StatusOverviewCards | Status value change | O(1) | Pure, memoized |
| RuntimeEventTimeline | Diagnostics array change | O(n*m) | Memoized categorization |
| PipelineFlowVisualization | RuntimeState change | O(1) | Pure, memoized |
| AdvancedLogsSection | Expand/collapse only | O(1) | Local state, no store deps |
| ObservabilityPanel | Any child prop change | O(1) | Wrapper only |

## Styling System

### Colors
- **Active:** `text-cyan-300`, `bg-cyan-400/10`, `border-cyan-300/20`
- **Healthy:** `text-emerald-300`, `bg-emerald-400/10`, `border-emerald-300/20`
- **Warning:** `text-amber-300`, `bg-amber-400/10`, `border-amber-300/20`
- **Error:** `text-rose-300`, `bg-rose-400/10`, `border-rose-300/20`
- **Default:** `text-slate-300`, `bg-white/5`, `border-white/10`

### Shadows & Glows
- Standard: `shadow-runtime` (subtle)
- Active Glow: `shadow-[0_0_16px_rgba(0,240,255,0.3)]` (cyan glow)
- No heavy shadows — keep minimal aesthetic

## Event Categories

Events are automatically categorized:
- **system:** health, backend
- **pipeline:** state changes, processing events
- **connection:** websocket, connection changes
- **error:** failures, errors

## Responsive Behavior

- **Mobile (< 768px):** 2-column card grid, full-width timeline
- **Tablet (768px-1024px):** 2x2 card grid, narrow sidebar hidden
- **Desktop (> 1024px):** Full 4-column cards, visible sidebar

## Integration Notes

- Reuses existing `useRuntimeStore` without modifications
- Works with existing WebSocket event stream
- No backend changes required
- Pure frontend UI enhancement
- Backwards compatible with all existing systems

## Future Extensibility

- Add real-time metrics (CPU/GPU/RAM)
- Implement event filtering UI
- Add diagnostics export functionality
- Create custom alert thresholds
- Build latency breakdown charts

## Development Guidelines

1. Keep components focused and single-responsibility
2. Always memoize diagnostic components
3. Use isolated store selectors (don't select entire state)
4. Maintain color consistency with existing design
5. Test performance with React DevTools Profiler
6. Never modify backend/websocket systems
7. Keep collapsible sections secondary to main content

## Testing Checklist

- [ ] Rapid event stream (100+ msgs/sec) doesn't cause jank
- [ ] Mobile layout works at all common widths
- [ ] Memoization prevents unnecessary redraws
- [ ] Collapsible sections animate smoothly
- [ ] Color coding matches design system
- [ ] Responsive grid works on all breakpoints
- [ ] Performance: <16ms frame time during updates
