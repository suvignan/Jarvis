import { app, BrowserWindow, shell } from 'electron';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const isDevelopment = !app.isPackaged;
const devServerUrl = process.env.VITE_DEV_SERVER_URL || 'http://127.0.0.1:5173';

function createWindow() {
	const window = new BrowserWindow({
		width: 1440,
		height: 960,
		minWidth: 1160,
		minHeight: 760,
		backgroundColor: '#050816',
		show: false,
		title: 'Jarvis Desktop Runtime V2',
		webPreferences: {
			preload: path.join(__dirname, 'preload.js'),
			contextIsolation: true,
			nodeIntegration: false,
			sandbox: false,
		},
	});

	window.once('ready-to-show', () => {
		window.show();
	});

	window.webContents.setWindowOpenHandler(({ url }) => {
		shell.openExternal(url);
		return { action: 'deny' };
	});

	if (isDevelopment) {
		window.loadURL(devServerUrl);
		window.webContents.openDevTools({ mode: 'detach' });
		return window;
	}

	window.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
	return window;
}

app.whenReady().then(() => {
	createWindow();

	app.on('activate', () => {
		if (BrowserWindow.getAllWindows().length === 0) {
			createWindow();
		}
	});
});

app.on('window-all-closed', () => {
	if (process.platform !== 'darwin') {
		app.quit();
	}
});