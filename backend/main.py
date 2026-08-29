"""
FastAPI Backend — AeroTwin MALE UAV Engine Digital Twin
===========================================================
Single source of truth for engine state. Runs a background asyncio task
that ticks the engine simulator (~1 Hz), pushes samples through
preprocessing -> feature engineering -> ML prediction -> digital twin ->
mission assessment -> SQLite storage, and broadcasts the resulting state
over WebSocket to all connected frontend clients.

Run:
    uvicorn main:app --reload
Docs:
    http://127.0.0.1:8000/docs
"""

from __future__ import annotations

import asyncio
import json
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from digital_twin.twin_state import DigitalTwin
from features.feature_engineering import build_feature_vector, feature_dict
from mission.mission_assessment import assess_mission
from prediction.predictor import Predictor
from preprocessing.preprocess import Preprocessor
from simulator.engine_simulator import EngineSimulator, Scenario
from storage.db import HistoryStore

app = FastAPI(title="AeroTwin UAV Engine Digital Twin API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------
# Global engine subsystem instances (single-engine prototype)
# ---------------------------------------------------------------------
simulator = EngineSimulator()
preprocessor = Preprocessor()
predictor = Predictor()
twin = DigitalTwin()
store = HistoryStore()

TICK_INTERVAL_SECONDS = 1.0

_engine_running = True
_mission_params = {"duration_hours": 2.0, "expected_load_percent": 60.0}
_latest_state: dict = {}
_connections: list[WebSocket] = []
_current_run_id = simulator.state.run_id
store.start_run(_current_run_id)


# ---------------------------------------------------------------------
# Core tick pipeline (shared by background loop AND REST "peek" calls)
# ---------------------------------------------------------------------
def run_pipeline_tick() -> dict:
    global _latest_state

    raw_sample = simulator.tick()
    result = preprocessor.process(raw_sample)
    cleaned, stats = result["cleaned"], result["stats"]

    features = feature_dict(cleaned, stats)
    vector = build_feature_vector(cleaned, stats)
    prediction = predictor.predict(vector, features["combined_degradation_index"])

    mission = assess_mission(
        rul_hours=prediction["rulHours"],
        health=prediction["health"],
        degradation=prediction["degradation"],
        fault_risk=prediction["faultRisk"],
        mission_duration_hours=_mission_params["duration_hours"],
        expected_load_percent=_mission_params["expected_load_percent"],
    )

    sensors = {
        "rpm": cleaned["rpm"],
        "temperature": cleaned["temperature"],
        "vibration": cleaned["vibration"],
        "pressure": cleaned["pressure"],
        "load": cleaned["load"],
        "scenario": raw_sample["scenario"],
    }
    state = twin.update(sensors, prediction, mission)
    state["runId"] = _current_run_id
    state["features"] = features

    store.insert_sample(_current_run_id, state)
    _latest_state = state
    return state


# ---------------------------------------------------------------------
# Background broadcast loop
# ---------------------------------------------------------------------
async def engine_loop():
    while True:
        if _engine_running:
            state = run_pipeline_tick()
            dead = []
            for ws in _connections:
                try:
                    await ws.send_text(json.dumps(state))
                except Exception:
                    dead.append(ws)
            for ws in dead:
                if ws in _connections:
                    _connections.remove(ws)
        await asyncio.sleep(TICK_INTERVAL_SECONDS)


@app.on_event("startup")
async def startup_event():
    asyncio.create_task(engine_loop())


# ---------------------------------------------------------------------
# REST models
# ---------------------------------------------------------------------
class ScenarioRequest(BaseModel):
    scenario: str  # one of Scenario enum values


class MissionRequest(BaseModel):
    duration_hours: float
    expected_load_percent: Optional[float] = 60.0


# ---------------------------------------------------------------------
# REST endpoints
# ---------------------------------------------------------------------
@app.get("/")
def root():
    return {
        "name": "AeroTwin UAV Engine Digital Twin API",
        "status": "ok",
        "docs": "/docs",
        "websocket": "/ws/engine",
    }


@app.get("/api/engine/status")
def get_status():
    return _latest_state or run_pipeline_tick()


@app.get("/api/engine/prediction")
def get_prediction():
    state = _latest_state or run_pipeline_tick()
    return {
        "health": state.get("health"),
        "degradation": state.get("degradation"),
        "faultRisk": state.get("faultRisk"),
        "faultType": state.get("faultType"),
        "anomalyScore": state.get("anomalyScore"),
        "rulHours": state.get("rulHours"),
        "timeToCriticalMinutes": state.get("timeToCriticalMinutes"),
        "status": state.get("status"),
    }


@app.get("/api/engine/mission-risk")
def get_mission_risk():
    state = _latest_state or run_pipeline_tick()
    return {
        "missionRisk": state.get("missionRisk"),
        "missionReadiness": state.get("missionReadiness"),
        "recommendation": state.get("recommendation"),
        "params": _mission_params,
    }


@app.get("/api/engine/history")
def get_history(run_id: Optional[str] = None, limit: int = 300):
    rid = run_id or _current_run_id
    return {"runId": rid, "samples": store.get_recent(rid, limit=limit)}


@app.get("/api/engine/runs")
def get_runs():
    return {"runs": store.list_runs()}


@app.get("/api/engine/runs/{run_id}")
def get_run_detail(run_id: str):
    return {"runId": run_id, "samples": store.get_run_samples(run_id)}


@app.post("/api/engine/start")
def start_engine():
    global _engine_running
    _engine_running = True
    return {"running": _engine_running}


@app.post("/api/engine/reset")
def reset_engine():
    global _current_run_id, _engine_running
    store.end_run(_current_run_id, twin._prev_status)
    simulator.reset()
    preprocessor.reset()
    twin.reset()
    _current_run_id = simulator.state.run_id
    store.start_run(_current_run_id)
    _engine_running = True

    # Pre-warm the rolling preprocessing buffer so rolling stats (std/roc)
    # aren't spiky on the very first ticks a client sees after reset.
    for _ in range(5):
        run_pipeline_tick()

    return {"runId": _current_run_id, "running": True}


@app.post("/api/engine/scenario")
def set_scenario(req: ScenarioRequest):
    try:
        Scenario(req.scenario)
    except ValueError:
        valid = [s.value for s in Scenario]
        return {"error": f"invalid scenario '{req.scenario}'", "valid": valid}
    simulator.set_scenario(req.scenario)
    return {"scenario": req.scenario}


@app.post("/api/engine/mission")
def set_mission(req: MissionRequest):
    _mission_params["duration_hours"] = req.duration_hours
    _mission_params["expected_load_percent"] = req.expected_load_percent or 60.0
    state = _latest_state or run_pipeline_tick()
    mission = assess_mission(
        rul_hours=state.get("rulHours", 0),
        health=state.get("health", 0),
        degradation=state.get("degradation", 0),
        fault_risk=state.get("faultRisk", 0),
        mission_duration_hours=_mission_params["duration_hours"],
        expected_load_percent=_mission_params["expected_load_percent"],
    )
    return mission


# ---------------------------------------------------------------------
# WebSocket
# ---------------------------------------------------------------------
@app.websocket("/ws/engine")
async def ws_engine(websocket: WebSocket):
    await websocket.accept()
    _connections.append(websocket)
    try:
        if _latest_state:
            await websocket.send_text(json.dumps(_latest_state))
        while True:
            # Keep the connection open; we don't require inbound messages,
            # but read (with a timeout-free await) so disconnects raise.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in _connections:
            _connections.remove(websocket)
