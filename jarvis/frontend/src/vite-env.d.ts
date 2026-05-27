/// <reference types="vite/client" />

interface Window {
	jarvis?: {
		platform: string;
		isElectron: boolean;
		version: string;
	};
}