from pathlib import Path

ROOT = Path("jarvis")

STRUCTURE = {

    # =========================================================
    # BACKEND
    # =========================================================
    "backend": {

        "app": {

            # =========================
            # API
            # =========================
            "api": {
                "routes": [
                    "voice_routes.py",
                    "tool_routes.py",
                    "health_routes.py",
                    "__init__.py"
                ],

                "__files__": [
                    "dependencies.py",
                    "__init__.py"
                ]
            },

            # =========================
            # CORE
            # =========================
            "core": [
                "config.py",
                "logger.py",
                "constants.py",
                "exceptions.py",
                "__init__.py"
            ],

            # =========================
            # AI
            # =========================
            "ai": [
                "llm_service.py",
                "embeddings_service.py",
                "prompt_manager.py",
                "model_router.py",
                "response_parser.py",
                "__init__.py"
            ],

            # =========================
            # VOICE
            # =========================
            "voice": [
                "stt_service.py",
                "tts_service.py",
                "audio_manager.py",
                "wakeword_service.py",
                "__init__.py"
            ],

            # =========================
            # MEMORY
            # =========================
            "memory": [
                "memory_service.py",
                "chroma_client.py",
                "retrieval_service.py",
                "embeddings_cache.py",
                "__init__.py"
            ],

            # =========================
            # TOOLS
            # =========================
            "tools": {

                "registry": [
                    "tool_registry.py",
                    "tool_executor.py",
                    "__init__.py"
                ],

                "system_tools": [
                    "app_tools.py",
                    "file_tools.py",
                    "process_tools.py",
                    "__init__.py"
                ],

                "browser_tools": [
                    "browser_controller.py",
                    "youtube_tools.py",
                    "__init__.py"
                ],

                "media_tools": [
                    "spotify_tools.py",
                    "volume_tools.py",
                    "__init__.py"
                ],

                "__files__": [
                    "__init__.py"
                ]
            },

            # =========================
            # SECURITY
            # =========================
            "security": [
                "permissions.py",
                "validator.py",
                "command_guard.py",
                "antivirus_service.py",
                "sandbox.py",
                "__init__.py"
            ],

            # =========================
            # AUTOMATION
            # =========================
            "automation": [
                "workflow_engine.py",
                "scheduler.py",
                "task_manager.py",
                "__init__.py"
            ],

            # =========================
            # DATABASE
            # =========================
            "database": {

                "migrations": [
                    "__init__.py"
                ],

                "__files__": [
                    "sqlite_client.py",
                    "models.py",
                    "__init__.py"
                ]
            },

            # =========================
            # SCHEMAS
            # =========================
            "schemas": [
                "tool_schema.py",
                "voice_schema.py",
                "ai_schema.py",
                "__init__.py"
            ],

            # =========================
            # SERVICES
            # =========================
            "services": [
                "assistant_service.py",
                "conversation_service.py",
                "__init__.py"
            ],

            # =========================
            # UTILS
            # =========================
            "utils": [
                "file_helpers.py",
                "audio_helpers.py",
                "time_helpers.py",
                "__init__.py"
            ],

            # =========================
            # MAIN
            # =========================
            "__files__": [
                "main.py",
                "__init__.py"
            ]
        },

        # =========================
        # TESTS
        # =========================
        "tests": [
            "__init__.py"
        ],

        # =========================
        # LOGS
        # =========================
        "logs": [],

        # =========================
        # ROOT FILES
        # =========================
        "__files__": [
            "requirements.txt",
            ".env",
            ".gitignore"
        ]
    },

    # =========================================================
    # FRONTEND
    # =========================================================
    "frontend": {

        "electron": [
            "main.js",
            "preload.js"
        ],

        "src": {

            "components": [
                "MicButton.jsx",
                "ChatWindow.jsx",
                "MessageBubble.jsx",
                "StatusBar.jsx",
                "SettingsPanel.jsx",
                "LogsPanel.jsx",
                "Sidebar.jsx"
            ],

            "pages": [
                "Home.jsx"
            ],

            "services": [
                "api.js"
            ],

            "store": [
                "useJarvisStore.js"
            ],

            "hooks": [],

            "styles": [],

            "__files__": [
                "App.jsx",
                "main.jsx"
            ]
        },

        "__files__": [
            "package.json",
            "vite.config.js",
            "README.md"
        ]
    },

    # =========================================================
    # INSTALLER
    # =========================================================
    "installer": [
        "install.bat",
        "install.sh"
    ],

    # =========================================================
    # SCRIPTS
    # =========================================================
    "scripts": [
        "start_jarvis.py",
        "download_models.py"
    ],

    # =========================================================
    # ROOT FILES
    # =========================================================
    "__files__": [
        "README.md"
    ]
}


def create_structure(base_path, structure):

    for name, content in structure.items():

        # Handle special file block
        if name == "__files__":

            for file_name in content:
                file_path = base_path / file_name
                file_path.touch(exist_ok=True)

                print(f"[FILE] {file_path}")

            continue

        current_path = base_path / name
        current_path.mkdir(parents=True, exist_ok=True)

        print(f"[DIR ] {current_path}")

        # If list -> create files
        if isinstance(content, list):

            for file_name in content:

                file_path = current_path / file_name
                file_path.touch(exist_ok=True)

                print(f"[FILE] {file_path}")

        # If dict -> recursive folders
        elif isinstance(content, dict):

            create_structure(current_path, content)


if __name__ == "__main__":

    ROOT.mkdir(exist_ok=True)

    create_structure(ROOT, STRUCTURE)

    print("\n================================")
    print("JARVIS STRUCTURE CREATED")
    print("================================")