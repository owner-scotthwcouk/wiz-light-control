import streamlit as st
import asyncio
import sys
import threading
from pywizlight import wizlight, PilotBuilder, discovery

if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

if "devices" not in st.session_state:
    st.session_state.devices = {}
if "discovered_ips" not in st.session_state:
    st.session_state.discovered_ips = set()
if "logs" not in st.session_state:
    st.session_state.logs = []
if "saved_scenes" not in st.session_state:
    st.session_state.saved_scenes = {}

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

async def run_discovery():
    messages = ["Starting WiZ device discovery on broadcast space 192.168.1.255..."]
    found_ips = set()
    try:
        bulbs = await discovery.discover_lights(broadcast_space="192.168.1.255")
        if bulbs:
            messages.append(f"Broadcast successful. Found {len(bulbs)} bulb(s).")
            for bulb in bulbs:
                found_ips.add(bulb.ip)
                messages.append(f"Discovered bulb at IP: {bulb.ip}")
        else:
            messages.append("WARNING: No bulbs found via broadcast.")
    except Exception as e:
        messages.append(f"FAILED: Exception during broadcast discovery: {e}")
    
    return found_ips, messages

async def control_light(ip_address: str, state: bool, brightness: int, rgb: tuple):
    messages = []
    target_state = 'ON' if state else 'OFF'
    messages.append(f"Sending command to {ip_address}: Power {target_state}")
    
    try:
        light = wizlight(ip_address)
        
        if not state:
            await light.turn_off()
            messages.append(f"SUCCESS: {ip_address} powered OFF.")
        else:
            pilot_payload = PilotBuilder(brightness=brightness, rgb=rgb)
            await light.turn_on(pilot_payload)
            messages.append(f"SUCCESS: {ip_address} powered ON with applied settings.")
            
        await asyncio.sleep(0.5)
        
    except Exception as e:
        messages.append(f"FAILED: Command to {ip_address} dropped. Exception: {e}")
        
    return messages

def stop_scene(ip):
    if f"scene_stop_{ip}" in st.session_state:
        st.session_state[f"scene_stop_{ip}"].set()

def scene_thread_runner(ip, colors, mode, speed, brightness, stop_event):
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

def start_scene(ip, colors, mode, speed, brightness):
    stop_scene(ip)
    stop_event = threading.Event()
    st.session_state[f"scene_stop_{ip}"] = stop_event
    thread = threading.Thread(target=scene_thread_runner, args=(ip, colors, mode, speed, brightness, stop_event))
    thread.start()
    st.session_state[f"scene_thread_{ip}"] = thread

def apply_light_settings(ip):
    stop_scene(ip)
    state = st.session_state[f"state_{ip}"]
    brightness = st.session_state[f"bright_{ip}"]
    color_hex = st.session_state[f"color_{ip}"]
    rgb_val = hex_to_rgb(color_hex)
    
    logs = asyncio.run(control_light(ip, state, brightness, rgb_val))
    st.session_state[f"status_{ip}"] = logs

def preview_scene_color(ip, color_key, bright_key):
    stop_scene(ip)
    color_hex = st.session_state[color_key]
    rgb_val = hex_to_rgb(color_hex)
    brightness = st.session_state.get(bright_key, 128)
    
    logs = asyncio.run(control_light(ip, state=True, brightness=brightness, rgb=rgb_val))
    st.session_state[f"status_{ip}"] = logs

def update_device_name(ip):
    st.session_state.devices[ip] = st.session_state[f"name_input_{ip}"]


st.set_page_config(page_title="WiZ Light Controller", layout="wide")
st.title("WiZ Light Controller")

st.header("1. Discovery")

if st.button("Discover Devices"):
    with st.spinner("Scanning network..."):
        ips, logs = asyncio.run(run_discovery())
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
            elif "WARNING" in log:
                st.warning(log)
            else:
                st.text(log)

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
                        start_scene(ip, sc_data["colors"], sc_data["mode"], sc_data["speed"], sc_data["brightness"])
                
                if st.button("Stop Scene", key=f"stop_builtin_{ip}"):
                    stop_scene(ip)
                    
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
                    start_scene(ip, selected_colors, scene_mode, scene_speed, scene_bright)
                if cb_cols[1].button("Stop Custom Scene", key=f"stop_custom_{ip}"):
                    stop_scene(ip)
                    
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
                            start_scene(ip, sc_data["colors"], sc_data["mode"], sc_data["speed"], sc_data["brightness"])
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
