import streamlit as st
import pandas as pd
import numpy as np
import json
import requests
import os
import config
import time
from gensim.models import Word2Vec
# --- CONFIG ---
st.set_page_config(page_title="osupred", layout="wide", page_icon="🔴")
MODEL_FILE = os.path.join(config.DATA_DIR, "osu_galaxy.model")
DB_FILE = os.path.join(config.DATA_DIR, "geometric_atlas.json")
TARGET_REC_COUNT = 15
TOP_PLAYER_RANK = 5000 
# --- CSS ---
st.markdown("""
<style>
    .stButton>button { width: 100%; border-radius: 8px; height: 3em; font-weight: bold; }
    h1 { text-align: center; margin-bottom: 0px; }
    div[data-testid="column"] { text-align: center; }
</style>
""", unsafe_allow_html=True)
# --- LOADERS ---
@st.cache_resource
def load_engine():
    if not os.path.exists(MODEL_FILE) or not os.path.exists(DB_FILE): return None, None, None, None
    model = Word2Vec.load(MODEL_FILE)
    with open(DB_FILE, "r") as f: map_db = json.load(f)
    map_ids = list(map_db.keys())
    matrix = np.array([
        [m['modded_sr'], m['bpm'], m['len'], m['aim_diff'], m['speed_diff'], m['stamina_diff']] 
        for m in map_db.values()
    ])
    return model, map_db, map_ids, matrix
model, map_db, map_keys, map_matrix = load_engine()
# --- AUTH & LIVE FETCH ---
def get_v2_token_sync():
    url = "https://osu.ppy.sh/oauth/token"
    data = {"client_id": config.CLIENT_ID, "client_secret": config.CLIENT_SECRET, "grant_type": "client_credentials", "scope": "public"}
    return requests.post(url, data=data).json()["access_token"]
def fetch_live_map_attributes(map_id, mod_str):
    """Fetches stats for a user's top play if it's missing from our DB."""
    try:
        token = get_v2_token_sync()
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        # 1. Static Data
        v1_resp = requests.get("https://osu.ppy.sh/api/get_beatmaps", params={"k": config.LEGACY_API_KEY, "b": map_id, "m": 0})
        if not v1_resp.json(): return None
        v1_data = v1_resp.json()[0]
        # 2. Calculated Data
        flags = {"NF": 1, "EZ": 2, "HD": 8, "HR": 16, "SD": 32, "DT": 64, "RX": 128, "HT": 256, "NC": 512, "FL": 1024, "SO": 4096, "PF": 16384}
        mod_int = sum(flags[m] for m in flags.keys() if m in mod_str)
        v2_url = f"https://osu.ppy.sh/api/v2/beatmaps/{map_id}/attributes"
        v2_resp = requests.post(v2_url, headers=headers, json={"mods": mod_int, "ruleset": "osu"})
        if v2_resp.status_code == 200:
            v2_attrs = v2_resp.json()['attributes']
            print(f"[LIVE] Success for {mod_str} (Int: {mod_int}): {v2_attrs['star_rating']:.2f}*")
            return {
                "modded_sr": v2_attrs['star_rating'],
                "bpm": float(v1_data['bpm']),
                "len": int(v1_data['total_length']),
                "od": float(v1_data['diff_overall']),
                "aim_diff": v2_attrs.get('aim_difficulty', 0),
                "speed_diff": v2_attrs.get('speed_difficulty', 0),
                "stamina_diff": v2_attrs.get('stamina_difficulty', 0),
                "title": f"{v1_data['artist']} - {v1_data['title']} [{v1_data['version']}]",
                "set_id": v1_data['beatmapset_id']
            }
    except: pass
    return None
def fetch_set_id_sync(map_id):
    """CRITICAL: Fetches only the set ID using V1 API for image recovery."""
    try:
        r = requests.get("https://osu.ppy.sh/api/get_beatmaps", params={"k": config.LEGACY_API_KEY, "b": map_id})
        if r.status_code == 200 and r.json():
            return r.json()[0].get('beatmapset_id')
    except: return None
# --- UTILS ---
def int_to_mod_string(mods_int):
    if not mods_int: return "NM"
    mods_int = int(mods_int)
    if mods_int == 0: return "NM"
    active = []
    if mods_int & 512: active.append("DT"); mods_int &= ~512; mods_int &= ~64
    if mods_int & 64: active.append("DT")
    if mods_int & 8: active.append("HD")
    if mods_int & 16: active.append("HR")
    return "".join(sorted(active)) or "NM"
def format_time(seconds):
    return f"{int(seconds // 60)}:{int(seconds % 60):02d}"
def analyze_style(plays):
    dt, hr, nm = 0, 0, 0
    for p in plays:
        m = int(p['enabled_mods'])
        if m & 64 or m & 512: dt += 1
        elif m & 16: hr += 1
        else: nm += 1
    if dt > hr and dt > nm: return "DT"
    if hr > nm: return "HR"
    return "NM"
# --- SEARCH LOGIC ---
def find_geometric_matches(target_vector, n=50):
    weights = np.array([5.0, 1.0, 0.5, 2.0, 2.0, 2.0])
    diffs = np.abs(map_matrix - target_vector) * weights
    dist = np.sum(diffs, axis=1)
    indices = np.argsort(dist)[:n]
    return [map_keys[i] for i in indices]
def recommend_transposer(plays, played_ids, user_avg, push_pct, style, map_db):
    print(f"\n[TRANSPOSER] Active. User Modded Avg: {user_avg:.2f}*")
    nm_vectors = []
    total_base_sr = 0
    base_count = 0
    # 1. CALIBRATION: Calculate True Base SR from history
    print("[TRANSPOSER] Calibrating Base SR from user plays...")
    for p in plays:
        m = int(p['enabled_mods'])
        mod = int_to_mod_string(m)
        mid = p['beatmap_id']
        is_relevant = False
        if style == "DT" and ("DT" in mod or "NC" in mod): is_relevant = True
        if style == "HR" and "HR" in mod: is_relevant = True
        nm_token = f"{mid}_NM"
        if nm_token in model.wv: nm_vectors.append(model.wv[nm_token])
        if is_relevant:
            if nm_token in map_db:
                total_base_sr += map_db[nm_token]['modded_sr']
                base_count += 1
            else:
                print(f"   [LIVE BASE] Fetching NM stats for {mid}...")
                stats = fetch_live_map_attributes(mid, "NM")
                if stats:
                    map_db[nm_token] = stats 
                    total_base_sr += stats['modded_sr']
                    base_count += 1
    if not nm_vectors or base_count == 0: 
        print("[TRANSPOSER] No relevant plays found for calibration.")
        return []
    target_base = total_base_sr / base_count
    print(f"[TRANSPOSER] User Base SR: {target_base:.2f}*")
    # 2. Search Galaxy
    centroid = np.mean(nm_vectors, axis=0)
    candidates = model.wv.most_similar(centroid, topn=1000)
    results = []
    min_proj = user_avg
    max_proj = user_avg * (1 + (push_pct / 100))
    if user_avg > 9.0: max_proj = 20.0
    for token, sim in candidates:
        mid, mod = token.split('_')
        if mod != "NM" or mid in played_ids or token not in map_db: continue
        stats = map_db[token]
        base_sr = stats['modded_sr']
        # Loose Filter on Base Map
        if (target_base - 0.8) <= base_sr <= (target_base + 0.8):
            # --- DUAL PATH PROJECTION ---
            # PATH A: Try HDDT
            target_mod = "HDDT"
            print(f"   [CHECK A] Verifying {mid} with HDDT...")
            live_stats = fetch_live_map_attributes(mid, target_mod)
            valid_data = None
            final_mod = None
            if live_stats:
                true_sr = live_stats['modded_sr']
                if min_proj <= true_sr <= max_proj:
                    print(f"      -> [MATCH A] HDDT {true_sr:.2f}*")
                    valid_data = live_stats
                    final_mod = "HDDT"
                # PATH B: If HDDT is TOO EASY, try HDDTHR
                elif true_sr < min_proj:
                     print(f"      -> [TOO EASY] HDDT {true_sr:.2f}* < {min_proj:.2f}*. Trying HDDTHR...")
                     dthr_stats = fetch_live_map_attributes(mid, "HDDTHR")
                     if dthr_stats:
                         dthr_sr = dthr_stats['modded_sr']
                         if min_proj <= dthr_sr <= max_proj:
                             print(f"      -> [MATCH B] HDDTHR {dthr_sr:.2f}*")
                             valid_data = dthr_stats
                             final_mod = "HDDTHR"
                             true_sr = dthr_sr
            # ADD RESULT IF EITHER PATH WORKED
            if valid_data and final_mod:
                results.append({
                    "data": valid_data, "mid": mid, "mod": final_mod, 
                    "sim": sim * 0.85, "type": "Transposer", 
                    "stars": true_sr 
                })
                if len(results) >= 10: break
    return results
# --- UI MAIN ---
st.title("osupred")
if not model:
    st.error("System Offline (Data Missing).")
    st.stop()
c1, c2 = st.columns([4, 1])
with c1:
    uid = st.text_input("User ID", placeholder="username", label_visibility="collapsed")
with c2:
    run = st.button("Go")
if run and uid:
    print(f"\n=== NEW SESSION: {uid} ===")
    with st.spinner("Thinking..."):
        # 1. Fetch
        try:
            u_req = requests.get("https://osu.ppy.sh/api/get_user", params={"k": config.LEGACY_API_KEY, "u": uid}).json()
            rank = int(u_req[0]['pp_rank'])
            plays = requests.get("https://osu.ppy.sh/api/get_user_best", params={"k": config.LEGACY_API_KEY, "u": uid, "limit": 50}).json()
            print(f"[FETCH] Rank: #{rank} | Plays: {len(plays)}")
        except Exception as e: 
            print(f"[ERROR] API Fetch Failed: {e}")
            st.error("User not found."); st.stop()
        if not plays: st.error("No plays found."); st.stop()
        # 2. Build Profile
        vectors = []; played_ids = set(); total_stats = np.zeros(6); valid_count = 0
        mod_counts = {"DT": 0, "HR": 0, "NM": 0}
        for p in plays[:25]:
            m = int(p['enabled_mods'])
            mod = int_to_mod_string(m)
            token = f"{p['beatmap_id']}_{mod}"
            played_ids.add(p['beatmap_id'])
            if m & 64 or m & 512: mod_counts["DT"] += 1
            elif m & 16: mod_counts["HR"] += 1
            else: mod_counts["NM"] += 1
            stats = map_db.get(token)
            if not stats:
                print(f"   [LIVE] Fetching missing map: {token} (Mod: {mod})")
                stats = fetch_live_map_attributes(p['beatmap_id'], mod)
                if stats: map_db[token] = stats
            if stats:
                vec = np.array([stats['modded_sr'], stats['bpm'], stats['len'], stats['aim_diff'], stats['speed_diff'], stats['stamina_diff']])
                total_stats += vec
                valid_count += 1
            if token in model.wv: vectors.append(model.wv[token])
        if valid_count == 0: 
            print("[FAIL] No valid stats found.")
            st.error("Insufficient data."); st.stop()
        user_avg_stats = total_stats / valid_count
        user_sr = user_avg_stats[0]
        style = max(mod_counts, key=mod_counts.get)
        print(f"[PROFILE] Skill: {user_sr:.2f}* | Style: {style}")
        push_pct = 6 if rank < TOP_PLAYER_RANK else 4
        # 3. Search Logic
        final_list = []
        if vectors:
            centroid = np.mean(vectors, axis=0)
            for tok, sim in model.wv.most_similar(centroid, topn=200):
                final_list.append({"token": tok, "sim": sim})
        target_geo = user_avg_stats.copy()
        target_geo[0] = user_sr * (1 + (push_pct/200))
        geo_tokens = find_geometric_matches(target_geo, n=50)
        for tok in geo_tokens:
            if not any(r['token'] == tok for r in final_list):
                final_list.append({"token": tok, "sim": 0.88})
        # Filter
        display_results = []
        min_sr = user_sr
        max_sr = user_sr * (1 + (push_pct / 100))
        if user_sr > 8.5: max_sr = 20.0
        for item in final_list:
            token = item['token']
            if token not in map_db: continue
            mid, mod_str = token.split('_')
            if mid in played_ids: continue
            if style == "DT" and "DT" not in mod_str: continue
            if style == "HR" and "HR" not in mod_str: continue
            d = map_db[token]
            if min_sr <= d['modded_sr'] <= max_sr:
                display_results.append({
                    "data": d, "mid": mid, "mod": mod_str,
                    "stars": d['modded_sr'], "sim": item['sim'], "type": item.get('type', 'Standard')
                })
        print(f"[FILTER] Found {len(display_results)} standard maps.")
        # Transposer
        needed = TARGET_REC_COUNT - len(display_results)
        should_transpose = (needed > 0) and (rank <= TOP_PLAYER_RANK or style == "DT")
        if should_transpose:
            print(f"[TRANSPOSER] Triggered. Needed: {needed}")
            extra = recommend_transposer(plays, played_ids, user_sr, push_pct, style, map_db)
            seen = set(r['mid'] for r in display_results)
            for r in extra:
                if r['mid'] not in seen:
                    display_results.append(r)
                    if len(display_results) >= TARGET_REC_COUNT + 5: break
        # 4. Render
        display_results.sort(key=lambda x: x['stars'], reverse=True)
        st.divider()
        for item in display_results[:TARGET_REC_COUNT]:
            d = item['data']
            bpm = d['bpm']
            length = d['len']
            
            if item.get('type') == "Transposer" or "DT" in item['mod']:
                bpm *= 1.5
                length /= 1.5

            with st.container():
                c1, c2 = st.columns([1, 6])
                
                # --- IMAGE RENDERING FIX ---
                with c1:
                    set_id = d.get('set_id')
                    # Check if set_id is missing, if so, attempt quick live fix
                    if not set_id or not str(set_id).isdigit() or int(set_id) == 0:
                        # Attempt quick fix: Fetch set ID if missing from DB
                        set_id = fetch_set_id_sync(item['mid'])
                    
                    if set_id and int(set_id) > 0:
                        cache_buster = int(time.time())
                        image_url = f"https://b.ppy.sh/thumb/{set_id}l.jpg?v={cache_buster}"
                        st.image(image_url, width='stretch')
                    else:
                        st.markdown("**(No Cover)**")
                
                with c2:
                    st.markdown(f"##### [{item['stars']:.2f}★ {item['mod']}] {d['title']}")
                    meta = f"**BPM:** {int(bpm)} • **Len:** {format_time(length)} • **OD:** {d['od']} • **Match:** {int(item['sim']*100)}%"
                    st.markdown(meta)
                    #st.markdown(f"[Open Map](https://osu.ppy.sh/b/{item['mid']})")
                st.divider()
