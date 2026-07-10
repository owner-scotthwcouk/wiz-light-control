# app.py
import streamlit as st
import os
from typing import Any

import requests


def get_setting(name: str) -> str:
    """Read a setting locally from the environment or from Streamlit secrets."""
    value = os.environ.get(name)
    if value:
        return value
    try:
        return str(st.secrets.get(name, ""))
    except FileNotFoundError:
        return ""


RELAY_URL = get_setting("RELAY_URL").rstrip("/")
RELAY_API_KEY = get_setting("RELAY_API_KEY")

if "devices" not in st.session_state:
    st.session_state.devices = {}
if "discovered_ips" not in st.session_state:
    st.session_state.discovered_ips = set()
if "logs" not in st.session_state:
    st.session_state.logs = []
if "saved_scenes" not in st.session_state:
    st.session_state.saved_scenes = {}
if "api_url" not in st.session_state:
    st.session_state.api_url = RELAY_URL

BUILT_IN_SCENES = {
    "Party": {"mode": "Flash", "speed": 0.5, "brightness": 255, "colors": ["#ff0000", "#00ff00", "#0000ff", "#ffff00", "#ff00ff"]},
    "Studying": {"mode": "Fade", "speed": 5.0, "brightness": 220, "colors": ["#ffffff", "#e0f7fa", "#f5f5f5"]},
    "Night time TV": {"mode": "Fade", "speed": 8.0, "brightness": 50, "colors": ["#1a1a2e", "#16213e", "#0f3460"]},
    "Movie": {"mode": "Fade", "speed": 6.0, "brightness": 30, "colors": ["#4b0082", "#000080", "#800000"]},
    "Ocean": {"mode": "Fade", "speed": 4.0, "brightness": 150, "colors": ["#0077be", "#00a8cc", "#00ffff"]},
    "Forest": {"mode": "Fade", "speed": 5.0, "brightness": 160, "colors": ["#2e8b57", "#3cb371", "#9acd32"]},
    "Sunset": {"mode": "Fade", "speed": 6.0, "brightness": 180, "colors": ["#ff4500", "#ff8c00", "#ffd700"]},
}

def hex_to_rgb(hex_color):
    hex_color = hex_color.lstrip('#')
    return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))

def relay_request(method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str | None]:
    relay_url = st.session_state.get("api_url", RELAY_URL).rstrip("/")
    if not relay_url or not RELAY_API_KEY:
        return None, "Relay is not configured. Set RELAY_URL and RELAY_API_KEY in Streamlit secrets."
    try:
        response = requests.request(
            method,
            f"{relay_url}{path}",
            json=payload,
            headers={
                "X-API-Key": RELAY_API_KEY,
                # Lets Streamlit Cloud call a free ngrok tunnel without its browser warning page.
                "ngrok-skip-browser-warning": "1",
            },
            timeout=15,
        )
        response.raise_for_status()
        return response.json(), None
    except (requests.RequestException, ValueError) as error:
        return None, f"Relay request failed: {error}"

def run_discovery():
    data, error = relay_request("GET", "/discover")
    if error:
        return set(), [f"FAILED: {error}"]
    ips = set(data.get("ips", []))
    messages = [f"Broadcast successful. Found {len(ips)} bulb(s)."]
    messages.extend(f"Discovered bulb at IP: {ip}" for ip in ips)
    return ips, messages

def control_light(ip_address: str, state: bool, brightness: int, rgb: tuple):
    _, error = relay_request("POST", "/control", {
        "ip": ip_address, "state": state, "brightness": brightness, "rgb": list(rgb),
    })
    if error:
        return [f"FAILED: {error}"]
    return [f"SUCCESS: {ip_address} powered {'ON' if state else 'OFF'}."]

def stop_scene(ip):
    _, error = relay_request("POST", "/scene/stop", {"ip": ip})
    if error:
        st.session_state[f"status_{ip}"] = [f"FAILED: {error}"]

def start_scene(ip, colors, mode, speed, brightness):
    _, error = relay_request("POST", "/scene/start", {
        "ip": ip, "colors": colors, "mode": mode, "speed": speed, "brightness": brightness,
    })
    if error:
        st.session_state[f"status_{ip}"] = [f"FAILED: {error}"]
def apply_light_settings(ip):
    state = st.session_state[f"state_{ip}"]
    brightness = st.session_state[f"bright_{ip}"]
    color_hex = st.session_state[f"color_{ip}"]
    rgb_val = hex_to_rgb(color_hex)
    
    logs = control_light(ip, state, brightness, rgb_val)
    st.session_state[f"status_{ip}"] = logs

def preview_scene_color(ip, color_key, bright_key):
    color_hex = st.session_state[color_key]
    rgb_val = hex_to_rgb(color_hex)
    brightness = st.session_state.get(bright_key, 128)
    
    logs = control_light(ip, state=True, brightness=brightness, rgb=rgb_val)
    st.session_state[f"status_{ip}"] = logs

def update_device_name(ip):
    st.session_state.devices[ip] = st.session_state[f"name_input_{ip}"]

st.set_page_config(page_title="WiZ Light Controller", layout="wide")
st.title("WiZ Light Controller")

api_url = st.text_input("Local Relay ngrok URL (e.g., https://xyz.ngrok-free.app)", value=st.session_state.api_url)
st.session_state.api_url = api_url.rstrip('/')

if not st.session_state.api_url:
    st.warning("Please provide your ngrok URL to establish a connection to your home network.")
    st.stop()

st.header("1. Discovery")

if st.button("Discover Devices"):
    with st.spinner("Scanning network..."):
        ips, logs = run_discovery()
        st.session_state.discovered_ips.update(ips)
        st.session_state.logs = logs
        
        for ip in ips:
            if ip not in st.session_state.devices:
                st.session_state.devices[ip] = f"Light_{ip.replace('.', '_')}"

if st.session_state.logs:
    with st.expander("View Discovery Logs"):
        for log in st.session_state.logs:
            if "SUCCESS" in log or "Discovered" in log:
                st.success(log)
            elif "FAILED" in log or "Exception" in log:
                st.error(log)
            else:
                st.info(log)

st.divider()

st.header("2. Device Control")

if not st.session_state.devices:
    st.info("No devices discovered yet. Click 'Discover Devices' to begin.")
else:
    cols = st.columns(len(st.session_state.devices) if len(st.session_state.devices) > 0 else 1)

    for idx, (ip, name) in enumerate(st.session_state.devices.items()):
        with cols[idx % len(cols)]:
            st.text_input("Device Name", value=name, key=f"name_input_{ip}", on_change=update_device_name, args=(ip,))
            st.caption(f"IP: {ip}")
            
            st.toggle("Power", key=f"state_{ip}", value=True, on_change=apply_light_settings, args=(ip,))
            st.slider("Brightness", 0, 255, 128, key=f"bright_{ip}", on_change=apply_light_settings, args=(ip,))
            st.color_picker("Color", "#ffffff", key=f"color_{ip}", on_change=apply_light_settings, args=(ip,))
            
            with st.expander("Scenes"):
                st.markdown("**Built-in Scenes**")
                bi_col1, bi_col2 = st.columns([2, 1])
                with bi_col1:
                    selected_builtin = st.selectbox("Select Preset", list(BUILT_IN_SCENES.keys()), key=f"builtin_{ip}")
                with bi_col2:
                    st.write("")
                    st.write("")
                    if st.button("Play Built-in", key=f"play_builtin_{ip}"):
                        sc_data = BUILT_IN_SCENES[selected_builtin]
                        start_cloud_scene(ip, sc_data["colors"], sc_data["mode"], sc_data["speed"], sc_data["brightness"])
                
                if st.button("Stop Scene", key=f"stop_builtin_{ip}"):
                    stop_cloud_scene(ip)
                    
                st.divider()
                st.markdown("**Custom Scene Builder**")
                
                scene_mode = st.selectbox("Mode", ["Flash", "Fade"], key=f"smode_{ip}")
                scene_speed = st.slider("Speed (Seconds)", 0.5, 10.0, 2.0, key=f"sspeed_{ip}")
                scene_bright = st.slider("Scene Brightness", 10, 255, 128, key=f"sbright_{ip}")
                
                num_colors = st.number_input("Number of Colors", min_value=1, max_value=10, value=3, step=1, key=f"num_colors_{ip}")
                
                default_palette = ["#ff0000", "#00ff00", "#0000ff", "#ffff00", "#00ffff", "#ff00ff", "#ffffff", "#ff8800", "#8800ff", "#00ff88"]
                
                selected_colors = []
                c_cols = st.columns(5)
                for i in range(num_colors):
                    with c_cols[i % 5]:
                        color = st.color_picker(
                            f"Color {i+1}", 
                            default_palette[i], 
                            key=f"sc{i}_{ip}",
                            on_change=preview_scene_color,
                            args=(ip, f"sc{i}_{ip}", f"sbright_{ip}")
                        )
                        selected_colors.append(color)
                
                cb_cols = st.columns(2)
                if cb_cols[0].button("Start Custom Scene", key=f"start_custom_{ip}"):
                    start_cloud_scene(ip, selected_colors, scene_mode, scene_speed, scene_bright)
                if cb_cols[1].button("Stop Custom Scene", key=f"stop_custom_{ip}"):
                    stop_cloud_scene(ip)
                    
                st.divider()
                st.markdown("**Save & Load Custom Scenes**")
                
                s_col1, s_col2 = st.columns([2, 1])
                with s_col1:
                    new_scene_name = st.text_input("Scene Name", key=f"sname_{ip}")
                with s_col2:
                    st.write("")
                    st.write("")
                    if st.button("Save Scene", key=f"save_btn_{ip}"):
                        if new_scene_name:
                            st.session_state.saved_scenes[new_scene_name] = {
                                "mode": scene_mode,
                                "speed": scene_speed,
                                "brightness": scene_bright,
                                "colors": selected_colors
                            }
                            st.success(f"Saved '{new_scene_name}'")
                        else:
                            st.error("Enter a name")

                if st.session_state.saved_scenes:
                    l_col1, l_col2, l_col3 = st.columns([2, 1, 1])
                    with l_col1:
                        load_scene = st.selectbox("Saved Scenes", options=list(st.session_state.saved_scenes.keys()), key=f"lscene_{ip}")
                    with l_col2:
                        st.write("")
                        st.write("")
                        if st.button("Play Saved", key=f"play_saved_{ip}"):
                            sc_data = st.session_state.saved_scenes[load_scene]
                            start_cloud_scene(ip, sc_data["colors"], sc_data["mode"], sc_data["speed"], sc_data["brightness"])
                    with l_col3:
                        st.write("")
                        st.write("")
                        if st.button("Delete", key=f"del_saved_{ip}"):
                            del st.session_state.saved_scenes[load_scene]
                            st.rerun()

            if f"status_{ip}" in st.session_state:
                for log in st.session_state[f"status_{ip}"]:
                    if "SUCCESS" in log:
                        st.success(log)
                    elif "FAILED" in log:
                        st.error(log)
                    else:
                        st.info(log)
