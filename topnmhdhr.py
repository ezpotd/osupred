import requests
import json
import time
import os
import config
from tqdm import tqdm

# OUTPUT
DB_FILE = os.path.join(config.DATA_DIR, "geometric_atlas.json")

# SETTINGS
MIN_STARS = 8.8
SEARCH_DEPTH = 10 

def get_v2_token():
    url = "https://osu.ppy.sh/oauth/token"
    data = {"client_id": config.CLIENT_ID, "client_secret": config.CLIENT_SECRET, "grant_type": "client_credentials", "scope": "public"}
    r = requests.post(url, data=data)
    return r.json()["access_token"]

def search_beatmapsets(token, cursor=None):
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    
    # FIX: Simplified Query Parameters
    params = {
        "q": f"stars>={MIN_STARS}", # Only filter by stars here
        "s": "ranked",               # Status filter
        "m": 0,                      # Standard mode
        "sort": "difficulty_desc",   # Sort by hardest
        "cursor_string": cursor
    }
    
    try:
        r = requests.get("https://osu.ppy.sh/api/v2/beatmapsets/search", headers=headers, params=params)
        if r.status_code == 200: return r.json()
    except: pass
    return None

def fetch_v2_attributes(map_id, token):
    url = f"https://osu.ppy.sh/api/v2/beatmaps/{map_id}/attributes"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    try:
        r = requests.post(url, headers=headers, json={"mods": 0, "ruleset_id": 0})
        if r.status_code == 200:
            a = r.json()['attributes']
            return {
                "modded_sr": a['star_rating'],
                "aim_diff": a.get('aim_difficulty', 0),
                "speed_diff": a.get('speed_difficulty', 0),
                "stamina_diff": a.get('stamina_difficulty', 0)
            }
    except: pass
    return None

def main():
    if not os.path.exists(DB_FILE): return print("Error: Run Step 4 first.")
    
    print("Loading Atlas...")
    with open(DB_FILE, "r") as f: map_db = json.load(f)
    print(f"Initial Size: {len(map_db)}")
    
    token = get_v2_token()
    
    print(f"\n--- Harvesting RANKED Maps > {MIN_STARS}★ (Debug Mode) ---")
    cursor = None
    count_added = 0
    
    for page in range(SEARCH_DEPTH):
        data = search_beatmapsets(token, cursor)
        
        if not data:
            print("   [DEBUG] API Request Failed (None returned).")
            break
            
        sets = data.get('beatmapsets', [])
        if not sets:
            print("   [DEBUG] API returned 0 beatmap sets. End of results.")
            break
        
        cursor = data.get('cursor_string')
        print(f"   Page {page+1}: Found {len(sets)} sets. Scanning...")
        
        for s in sets:
            for m in s['beatmaps']:
                # Double Check Logic
                if m['mode_int'] == 0 and m['difficulty_rating'] >= MIN_STARS and m['status'] == 'ranked':
                    token_key = f"{m['id']}_NM"
                    
                    if token_key not in map_db:
                        # Fetch Geometry
                        v2 = fetch_v2_attributes(m['id'], token)
                        if v2:
                            map_db[token_key] = {
                                "modded_sr": v2['modded_sr'],
                                "bpm": m['bpm'],
                                "len": m['total_length'],
                                "od": m['accuracy'],
                                "set_id": s['id'],
                                "max_combo": 0, 
                                "aim_diff": v2['aim_diff'],
                                "speed_diff": v2['speed_diff'],
                                "stamina_diff": v2['stamina_diff'],
                                "title": f"{s['artist']} - {s['title']} [{m['version']}]"
                            }
                            count_added += 1
                            print(f"      [NEW] {map_db[token_key]['title'][:40]}... ({v2['modded_sr']:.2f}★)")
                        
                        time.sleep(0.1)
        
        if not cursor: break
        time.sleep(1)
        
    print(f"-> Added {count_added} High-SR Ranked maps.")

    print(f"\nSUCCESS! Saving updated Atlas...")
    with open(DB_FILE, "w") as f: json.dump(map_db, f)

if __name__ == "__main__":
    main()