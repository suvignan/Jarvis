# Jarvis Frontend - React Web Application

Modern React frontend for the Jarvis voice assistant with real-time chat, audio recording, and response playback.

## Technology Stack

- **React** - UI framework
- **Vite** - Build tool & dev server
- **Zustand** - State management
- **Axios** - HTTP client
- **Electron** - Desktop app wrapper
- **TailwindCSS** - Styling (optional)

## Project Structure

```
frontend/
├── src/
│   ├── components/           # Reusable UI components
│   │   ├── ChatWindow.jsx    # Main chat interface
│   │   ├── MessageBubble.jsx # Message display
│   │   ├── MicButton.jsx     # Record button
│   │   ├── LogsPanel.jsx     # Activity logs
│   │   ├── SettingsPanel.jsx # Configuration UI
│   │   ├── Sidebar.jsx       # Navigation
│   │   └── StatusBar.jsx     # Connection status
│   │
│   ├── hooks/                # Custom React hooks
│   │   ├── useVoiceRecorder.js
│   │   ├── useAudioPlayback.js
│   │   └── useApi.js
│   │
│   ├── pages/                # Page components
│   │   └── Home.jsx          # Main page
│   │
│   ├── services/             # API integration
│   │   └── api.js            # Axios client & endpoints
│   │
│   ├── store/                # Zustand store
│   │   └── useJarvisStore.js # Global state
│   │
│   ├── styles/               # Global styles
│   │   └── App.css
│   │
│   ├── App.jsx               # Root component
│   └── main.jsx              # Entry point
│
├── electron/                 # Desktop app
│   ├── main.js               # Electron main process
│   └── preload.js            # IPC bridge
│
├── index.html                # HTML template
├── vite.config.js            # Vite configuration
├── package.json              # Dependencies
└── README.md                 # This file
```

## Setup

### Prerequisites

- Node.js 16+ with npm
 - Backend running at `http://127.0.0.1:8001`

### Installation

```bash
cd jarvis/frontend

# Install dependencies
npm install

# Start development server (runs on http://localhost:3000)
npm run dev
```

### Build for Production

```bash
npm run build
npm run preview  # Preview production build
```

## Available Scripts

### Development

```bash
npm run dev
```

Starts Vite dev server with hot module replacement.

### Build

```bash
npm run build
```

Creates optimized production build in `dist/` directory.

### Preview

```bash
npm run preview
```

Preview production build locally.

### Electron (Desktop)

```bash
npm run electron
```

Launches Electron desktop application.

```bash
npm run electron:dev
```

Development mode with hot reload.

### Type Checking (if using JSDoc)

```bash
npm run type-check
```

## Component Guide

### ChatWindow

Main chat interface with message display and input.

```jsx
import ChatWindow from './components/ChatWindow';

function App() {
  return <ChatWindow />;
}
```

Props:
- `messages` - Array of message objects
- `onSendMessage` - Callback when message sent
- `isLoading` - Show loading state

### MicButton

Record audio from microphone.

```jsx
import MicButton from './components/MicButton';

<MicButton onRecordingComplete={handleAudio} />
```

Props:
- `onRecordingComplete` - Callback with audio data
- `recordingTime` - Max recording duration
- `disabled` - Disable button

### StatusBar

Show connection and service status.

```jsx
import StatusBar from './components/StatusBar';

<StatusBar 
  backendConnected={true}
  sttReady={true}
  ttsReady={true}
/>
```

### SettingsPanel

Configuration interface.

```jsx
import SettingsPanel from './components/SettingsPanel';

<SettingsPanel 
  settings={appSettings}
  onSettingsChange={updateSettings}
/>
```

## State Management with Zustand

### useJarvisStore Hook

```javascript
import { useJarvisStore } from './store/useJarvisStore';

function MyComponent() {
  const messages = useJarvisStore((state) => state.messages);
  const addMessage = useJarvisStore((state) => state.addMessage);
  
  return (
    <div>
      {messages.map(msg => <p>{msg.text}</p>)}
      <button onClick={() => addMessage('Hello')}>
        Send
      </button>
    </div>
  );
}
```

Store state:
- `messages` - Chat history
- `isRecording` - Mic recording state
- `isPlayingAudio` - Audio playback state
- `isLoading` - API call loading state
- `error` - Current error message
- `settings` - App settings

Store actions:
- `addMessage(text, role)` - Add message to chat
- `clearMessages()` - Clear chat history
- `setRecording(bool)` - Update recording state
- `setError(text)` - Set error message
- `updateSettings(settings)` - Update app settings

## API Integration

### api.js Service

```javascript
import { 
  transcribeAudio,
  synthesizeSpeech,
  sendMessage 
} from './services/api';

// Transcribe audio
const transcript = await transcribeAudio(audioFile, 'en');

// Generate speech
const audioFile = await synthesizeSpeech('Hello, world!');

// Chat with AI
const response = await sendMessage('What is 2+2?', true);
```

### HTTP Client

Uses Axios with base URL configured in `services/api.js`:

```javascript
// Default: http://127.0.0.1:8001/api
const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8001/api';
```

Change via environment variable:
```bash
VITE_API_URL=http://production-api.com npm run dev
```

## Audio Handling

### Recording Audio

```javascript
import useVoiceRecorder from './hooks/useVoiceRecorder';

function RecordButton() {
  const { isRecording, startRecording, stopRecording } = useVoiceRecorder();
  
  return (
    <button 
      onClick={isRecording ? stopRecording : startRecording}
    >
      {isRecording ? 'Stop' : 'Record'}
    </button>
  );
}
```

### Playing Audio

```javascript
import useAudioPlayback from './hooks/useAudioPlayback';

function AudioPlayer() {
  const { isPlaying, play, stop } = useAudioPlayback();
  
  const handlePlay = async () => {
    await play('http://localhost:8001/audio/response.wav');
  };
  
  return (
    <button onClick={isPlaying ? stop : handlePlay}>
      {isPlaying ? 'Stop' : 'Play'}
    </button>
  );
}
```

## Styling

### Vite CSS Import

```javascript
import './styles/App.css';
```

### Component Styling

```jsx
function MyComponent() {
  return (
    <div className="container">
      <h1>Hello</h1>
    </div>
  );
}
```

## Environment Variables

Create `.env.local` in `frontend/` directory:

```env
# Backend API
VITE_API_URL=http://127.0.0.1:8001/api

# App configuration
VITE_APP_NAME=Jarvis
VITE_MAX_RECORDING_TIME=30000
VITE_AUTO_PLAY_AI_RESPONSE=true
```

Access in code:
```javascript
const apiUrl = import.meta.env.VITE_API_URL;
const appName = import.meta.env.VITE_APP_NAME;
```

## Error Handling

### Global Error Boundary

```jsx
function ErrorBoundary({ children }) {
  const [hasError, setHasError] = useState(false);
  
  if (hasError) {
    return <div>Something went wrong. Please refresh.</div>;
  }
  
  return children;
}
```

### API Error Handling

```javascript
try {
  const response = await transcribeAudio(audioFile);
} catch (error) {
  if (error.response?.status === 404) {
    // Handle not found
  } else if (error.response?.status === 500) {
    // Handle server error
  } else {
    // Handle network error
  }
}
```

## Performance Optimization

### Code Splitting

Vite automatically code-splits by route:

```jsx
import { lazy, Suspense } from 'react';

const Settings = lazy(() => import('./pages/Settings'));

<Suspense fallback={<div>Loading...</div>}>
  <Settings />
</Suspense>
```

### Image Optimization

```jsx
<img 
  src="/image.png"
  alt="Description"
  loading="lazy"
/>
```

### Memoization

```javascript
import { useMemo, useCallback } from 'react';

function MyComponent({ data }) {
  const processedData = useMemo(() => {
    return data.filter(item => item.valid);
  }, [data]);
  
  const handleClick = useCallback(() => {
    console.log('Clicked');
  }, []);
}
```

## Desktop App (Electron)

### Running Desktop App

```bash
npm run electron
```

Opens Electron window with the React app.

### Building Desktop Distributable

```bash
npm run electron:build
```

Creates `.exe` installer for distribution.

### IPC Communication

Preload script enables secure IPC:

```javascript
// In preload.js
const { ipcRenderer } = require('electron');

window.api = {
  send: (channel, args) => ipcRenderer.send(channel, args),
  on: (channel, handler) => ipcRenderer.on(channel, handler),
};
```

Use in React:

```javascript
window.api.send('start-recording');
window.api.on('recording-complete', (data) => {
  console.log('Recording complete:', data);
});
```

## Testing

### Jest Setup

```bash
npm install --save-dev jest @testing-library/react
npm install --save-dev @vitejs/plugin-react
```

### Example Test

```javascript
// __tests__/ChatWindow.test.jsx
import { render, screen } from '@testing-library/react';
import ChatWindow from '../components/ChatWindow';

test('renders chat window', () => {
  render(<ChatWindow />);
  expect(screen.getByRole('textbox')).toBeInTheDocument();
});
```

### Run Tests

```bash
npm test
```

## Troubleshooting

### Backend Not Responding

```javascript
// frontend/src/services/api.js
const API_BASE_URL = 'http://127.0.0.1:8001/api';  // Change IP/port here

// Verify backend is running
curl http://127.0.0.1:8001/api/health
```

### Audio Not Recording

1. Check browser microphone permission
2. Test microphone in browser settings
3. Check browser console for errors

### Slow Performance

1. Check network tab in browser DevTools
2. Reduce audio quality/bitrate
3. Enable Vite build optimization
4. Clear browser cache

### Blank Page

1. Check browser console (F12) for errors
2. Verify Vite dev server is running: `npm run dev`
3. Try hard refresh: `Ctrl+Shift+R` (Cmd+Shift+R on Mac)

## Browser Support

- Chrome/Chromium - Full support
- Firefox - Full support
- Safari - Full support (microphone may require HTTPS)
- Edge - Full support

## Development Tips

### Hot Module Replacement

Changes to components instantly update without page reload.

```bash
npm run dev
```

Just save your file and browser updates automatically.

### React DevTools

Install React DevTools browser extension for debugging:
- Chrome: React Developer Tools
- Firefox: React DevTools

### Network Debugging

Use browser DevTools Network tab to inspect API calls:

1. Open DevTools (F12)
2. Go to Network tab
3. Record and interact with app
4. Click request to see details

## Production Deployment

### Build Frontend

```bash
npm run build
```

Creates `dist/` folder with optimized files.

### Deploy to Static Host

Copy `dist/` contents to your host (Netlify, Vercel, GitHub Pages, etc.)

### Update Backend URL

For production, set the API URL:

```bash
VITE_API_URL=https://api.example.com npm run build
```

Or update in `.env.production`:

```env
VITE_API_URL=https://api.example.com
```

## Resources

- Vite: https://vitejs.dev/
- React: https://react.dev/
- Zustand: https://github.com/pmndrs/zustand
- Axios: https://axios-http.com/
- Electron: https://www.electronjs.org/

## Contributing

1. Create feature branch: `git checkout -b feature/my-feature`
2. Make changes
3. Test: `npm run dev`
4. Build: `npm run build`
5. Submit PR

## License

MIT License

---

**Quick Start**:

```bash
# Terminal 1: Start backend
cd jarvis/backend
python -m uvicorn app.main:app --reload

# Terminal 2: Start frontend
cd jarvis/frontend
npm install
npm run dev

# Open browser: http://localhost:3000
```

**Need Help?**

- Check backend logs: `jarvis/backend/logs/jarvis.log`
- Check browser console: F12 → Console
- Review API: See `jarvis/backend/README.md`
