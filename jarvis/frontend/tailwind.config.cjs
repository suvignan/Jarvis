/** @type {import('tailwindcss').Config} */
module.exports = {
	content: ["./index.html", "./src/**/*.{js,jsx,ts,tsx}"],
	theme: {
		extend: {
			colors: {
				ink: {
					950: "#050816",
					900: "#0a1222",
					800: "#111c33",
					700: "#1c2c4a",
				},
				glow: {
					mint: "#6ef3d6",
					aqua: "#63d7ff",
					amber: "#f7c86b",
					rose: "#ff7e9d",
				},
			},
			boxShadow: {
				runtime: "0 0 0 1px rgba(255,255,255,0.06), 0 24px 80px rgba(0,0,0,0.45)",
			},
			backgroundImage: {
				"runtime-grid":
					"linear-gradient(rgba(255,255,255,0.05) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.05) 1px, transparent 1px)",
			},
			keyframes: {
				breathing: {
					"0%, 100%": { transform: "scale(1)" },
					"50%": { transform: "scale(1.08)" },
				},
				"pulse-soft": {
					"0%, 100%": { opacity: "1" },
					"50%": { opacity: "0.7" },
				},
				"pulse-gentle": {
					"0%, 100%": { opacity: "1" },
					"50%": { opacity: "0.85" },
				},
				"pulse-ring": {
					"0%": { transform: "scale(0.95)", opacity: "1" },
					"100%": { transform: "scale(1.3)", opacity: "0" },
				},
			},
			animation: {
				breathing: "breathing 4s ease-in-out infinite",
				"pulse-soft": "pulse-soft 3s ease-in-out infinite",
				"pulse-gentle": "pulse-gentle 3.5s ease-in-out infinite",
				"pulse-ring": "pulse-ring 2s ease-out infinite",
			},
		},
	},
	plugins: [],
};