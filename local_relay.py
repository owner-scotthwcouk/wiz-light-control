# local_relay.py
import asyncio
import os
import secrets
import sys
import threading
from typing import List, Tuple
from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel
from pywizlight import wizlight, PilotBuilder, discovery

if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

app = FastAPI()
scene_stop_events = {}
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(api_key: str | None = Security(api_key_header)) -> None:
    """Protect a relay exposed through a public tunnel."""
    expected_key = os.environ.get("RELAY_API_KEY")
    if not expected_key:
        raise HTTPException(status_code=503, detail="RELAY_API_KEY is not configured")
    if not api_key or not secrets.compare_digest(api_key, expected_key):
        raise HTTPException(status_code=401, detail="Invalid relay API key")

class ControlCmd(BaseModel):
    ip: str
    state: bool
    brightness: int
    rgb: Tuple[int, int, int]

class SceneCmd(BaseModel):
    ip: str
    colors: List[str]
    mode: str
    speed: float
    brightness: int

class StopCmd(BaseModel):
    ip: str

def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    hex_color = hex_color.lstrip('#')
    return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))

@app.get("/discover", dependencies=[Depends(require_api_key)])
async def run_discovery():
    bulbs = await discovery.discover_lights(broadcast_space="192.168.1.255")
    return {"ips": [bulb.ip for bulb in bulbs] if bulbs else []}

@app.post("/control", dependencies=[Depends(require_api_key)])
async def control_light(cmd: ControlCmd):
    if cmd.ip in scene_stop_events:
        scene_stop_events[cmd.ip].set()
        
    light = wizlight(cmd.ip)
    if not cmd.state:
        await light.turn_off()
    else:
        await light.turn_on(PilotBuilder(brightness=cmd.brightness, rgb=cmd.rgb))
    return {"status": "SUCCESS"}

def scene_thread_runner(ip: str, colors: List[str], mode: str, speed: float, brightness: int, stop_event: threading.Event):
    async def custom_sleep(duration):
        if duration <= 0: return False
        steps = max(1, int(duration / 0.1))
        for _ in range(steps):
            if stop_event.is_set(): return True
            await asyncio.sleep(duration / steps)
        return False

    async def _loop():
        light = wizlight(ip)
        rgb_colors = [hex_to_rgb(c) for c in colors]
        num_colors = len(rgb_colors)
        color_index = 0
        
        while not stop_event.is_set():
            current_rgb = rgb_colors[color_index]
            
            if mode == "Flash":
                await light.turn_on(PilotBuilder(brightness=brightness, rgb=current_rgb))
                if await custom_sleep(speed): break
                color_index = (color_index + 1) % num_colors
                
            elif mode == "Fade":
                next_index = (color_index + 1) % num_colors
                next_rgb = rgb_colors[next_index]
                
                r1, g1, b1 = current_rgb
                r2, g2, b2 = next_rgb
                
                steps = max(10, int(speed * 10))
                sleep_time = speed / steps
                
                for i in range(1, steps + 1):
                    if stop_event.is_set(): break
                    r = int(r1 + (r2 - r1) * (i / steps))
                    g = int(g1 + (g2 - g1) * (i / steps))
                    b = int(b1 + (b2 - b1) * (i / steps))
                    
                    await light.turn_on(PilotBuilder(brightness=brightness, rgb=(r, g, b)))
                    if await custom_sleep(sleep_time): break
                    
                color_index = next_index

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(_loop())
    loop.close()

@app.post("/scene/start", dependencies=[Depends(require_api_key)])
async def start_scene(cmd: SceneCmd):
    if cmd.ip in scene_stop_events:
        scene_stop_events[cmd.ip].set()
        
    stop_event = threading.Event()
    scene_stop_events[cmd.ip] = stop_event
    thread = threading.Thread(target=scene_thread_runner, args=(cmd.ip, cmd.colors, cmd.mode, cmd.speed, cmd.brightness, stop_event))
    thread.start()
    return {"status": "SUCCESS"}

@app.post("/scene/stop", dependencies=[Depends(require_api_key)])
async def stop_scene(cmd: StopCmd):
    if cmd.ip in scene_stop_events:
        scene_stop_events[cmd.ip].set()
    return {"status": "SUCCESS"}


if __name__ == "__main__":
    # Allow running this module directly for local testing:
    # pip install uvicorn
    import uvicorn

    uvicorn.run("local_relay:app", host="0.0.0.0", port=8000)
