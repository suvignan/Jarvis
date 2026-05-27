import { contextBridge } from 'electron';

contextBridge.exposeInMainWorld('jarvis', {
	platform: process.platform,
	isElectron: true,
	version: process.env.npm_package_version || '0.0.0',
});