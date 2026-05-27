"""Realtime runtime websocket route for frontend visualization."""

from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.runtime_event_hub import get_runtime_event_hub


router = APIRouter(prefix="/runtime", tags=["runtime"])


@router.websocket("/ws")
async def runtime_websocket(websocket: WebSocket) -> None:
	await websocket.accept()
	hub = get_runtime_event_hub()
	app_state = websocket.app.state
	health_manager = getattr(app_state, "health_manager", None)
	health_snapshot = health_manager.to_dict() if health_manager is not None else {}

	await websocket.send_json({
		"type": "websocket_connected",
		"timestamp": 0,
		"payload": {
			"status": "connected",
			"backend_health": health_snapshot.get("status", "unknown"),
			"services": health_snapshot.get("services", {}),
		},
	})

	if health_snapshot:
		await websocket.send_json({
			"type": "diagnostic",
			"timestamp": 0,
			"payload": {
				"label": "backend.health",
				"value": health_snapshot.get("status", "unknown"),
				"services": health_snapshot.get("services", {}),
			},
		})

	subscriber = hub.subscribe()

	try:
		while True:
			event = await subscriber.get()
			await websocket.send_json(event)
	except WebSocketDisconnect:
		pass
	finally:
		hub.publish("websocket_disconnected", payload={"status": "disconnected"})
		hub.unsubscribe(subscriber)
		try:
			await websocket.close()
		except Exception:
			pass
