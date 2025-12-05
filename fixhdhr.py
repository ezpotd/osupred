import requests
import json
import time
import os
import config
from tqdm import tqdm

# OUTPUT: This script UPDATES the existing Atlas file.
DB_FILE = os.path.join(config.DATA_DIR, "geometric_atlas.json")

# SETTINGS
MIN_STARS_THRESHOLD = 8.8 

# --- AUTH & V2 FETCH HELPERS ---
def get_v2_token():
    """Authenticates for V2 access token."""
    url = "https://osu.ppy.sh/oauth/token"
    data = {"client_id": config.CLIENT_ID, "client_secret": config.CLIENT_SECRET, "grant_type": "client_credentials", "scope": "public"}
    r = requests.post(url, data=data)
    if r.status_code != 200: raise Exception(f"Auth Failed: {r.text}")
    return r.json()["access_token"]

def fetch_v2_attributes(map_id, mod_int, token):
    """Fetches calculated attributes for a specific mod combination (V2 API)."""
    url = f"https://osu.ppy.sh/api/v2/beatmaps/{map_id}/attributes"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    
    for attempt in range(3):
        try:
            r = requests.post(url, headers=headers, json={"mods": mod_int, "ruleset_id": 0})
            if r.status_code == 200:
                a = r.json()['attributes']
                return {
                    "modded_sr": a['star_rating'],
                    "aim_diff": a.get('aim_difficulty', 0),
                    "speed_diff": a.get('speed_difficulty', 0),
                    "stamina_diff": a.get('stamina_difficulty', 0)
                }
            elif r.status_code in [401, 403, 429]: # Handle token refresh/rate limit
                time.sleep(2)
                continue
        except: pass
    return None

def main():
    if not os.path.exists(DB_FILE): return print("Error: Geometric Atlas not found. Run Step 4 first.")
    
    print("Loading existing Atlas for augmentation...")
    with open(DB_FILE, "r") as f:
        map_db = json.load(f)

    token = get_v2_token()
    initial_size = len(map_db)
    tokens_to_process = []
    
    # 1. IDENTIFY TARGET NM BASE MAPS (SR >= 8.8)
    for token_key, data in map_db.items():
        # Check NM base token AND difficulty threshold
        if token_key.endswith("_NM") and data['modded_sr'] >= MIN_STARS_THRESHOLD:
            tokens_to_process.append((token_key, data))
            
    print(f"Identified {len(tokens_to_process)} unique base maps (>= {MIN_STARS_THRESHOLD}*) for augmentation.")
    
    count_added = 0
    
    # 2. AUGMENTATION LOOP
    for nm_token, base_data in tqdm(tokens_to_process, desc="Augmenting Mod Variations"):
        map_id = nm_token.split('_')[0]
        
        # Define the necessary new tokens (NM has already been calculated)
        MOD_AUGMENTS = {
            "HD": 8,            # Hidden
            "HR": 16,           # Hard Rock
            "HDHR": 24          # Hidden + Hard Rock
        }
        
        # Determine shared base metadata for copying
        meta = {k: v for k, v in base_data.items() if k not in ['modded_sr', 'aim_diff', 'speed_diff', 'stamina_diff']}

        # Perform 3 separate V2 calculations
        for mod_name, mod_int in MOD_AUGMENTS.items():
            token_key = f"{map_id}_{mod_name}"
            
            # Skip if this specific token already exists
            if token_key in map_db: continue
            
            v2_attrs = fetch_v2_attributes(map_id, mod_int, token)
            
            if v2_attrs:
                # Save the new, accurately calculated token
                map_db[token_key] = {**v2_attrs, **meta}
                count_added += 1
                print(f"      [ADDED] {token_key} -> SR {v2_attrs['modded_sr']:.2f}★")
            
            time.sleep(0.1) # Throttle V2 calls

    print(f"\nJOB COMPLETE. Added {count_added} tokens.")
    print(f"Final Atlas Size: {len(map_db)}")
    
    # 3. Save the final, augmented database
    with open(DB_FILE, "w") as f: json.dump(map_db, f)

if __name__ == "__main__":
    main()