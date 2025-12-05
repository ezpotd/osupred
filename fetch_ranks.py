import asyncio
import aiohttp
import requests
import json
import random
import os
import time
import config
from tqdm.asyncio import tqdm

# --- CONFIGURATION ---
OUTPUT_FILE = os.path.join(config.DATA_DIR, "training_sentences_atlas.json")

# TARGET QUOTAS (Expanded to catch the bottom of the ladder)
TARGET_COUNTS = {
    'GODS':      {'min': 1,       'max': 10_000,   'target': 100},
    'PROS':      {'min': 10_001,  'max': 100_000,  'target': 200},
    'NORMIES':   {'min': 100_001, 'max': 600_000,  'target': 400},
    'BEGINNERS': {'min': 600_001, 'max': 2_500_000,'target': 300} # NEW: The 600k+ club
}

# --- COUNTRY STRATEGY ---
# High density: Good for Gods/Pros
COUNTRIES_HIGH = ["US", "KR", "DE", "JP", "RU"] 
# Mid density: Good for Normies (100k-400k)
COUNTRIES_MID  = ["BR", "PL", "ID", "FR", "GB", "CA", "PH", "MY"]
# Low density: CRITICAL for Beginners (400k-2m)
# In these countries, page 100-200 often reaches Global Rank 1m+
COUNTRIES_LOW  = ["TH", "VN", "TR", "CL", "MX", "AR", "PE", "IN", "EG", "SA", "RO", "GR"]

# --- MOD CONVERSION ---
COMPETITIVE_MODS = {2: "EZ", 8: "HD", 16: "HR", 64: "DT", 256: "HT", 1024: "FL"}
def int_to_mod_string(mods_int):
    if mods_int == 0: return "NM"
    active_mods = []
    if mods_int & 512: active_mods.append("DT"); mods_int &= ~512; mods_int &= ~64
    for flag, name in COMPETITIVE_MODS.items():
        if mods_int & flag: active_mods.append(name)
    return "".join(sorted(active_mods))

# --- API HELPERS ---
def get_oauth_token():
    url = "https://osu.ppy.sh/oauth/token"
    data = {"client_id": config.CLIENT_ID, "client_secret": config.CLIENT_SECRET, "grant_type": "client_credentials", "scope": "public"}
    r = requests.post(url, data=data)
    if r.status_code != 200: raise Exception(f"V2 Auth Failed: {r.text}")
    return r.json()["access_token"]

async def fetch_user_best(session, user_id):
    url = "https://osu.ppy.sh/api/get_user_best"
    params = {"k": config.LEGACY_API_KEY, "u": user_id, "limit": 100, "type": "id", "m": 0}
    try:
        async with session.get(url, params=params) as resp:
            if resp.status == 200: return await resp.json()
    except: return None
    return None

# --- HARVESTING LOGIC ---

def get_stratified_users():
    token = get_oauth_token()
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    unique_candidates = {}

    print("--- Phase 1: Harvesting Candidates ---")

    # 1. GLOBAL (Gods)
    print("   Scanning Global (1-10k)...")
    for page in range(1, 201, 10): 
        try:
            r = requests.get(f"https://osu.ppy.sh/api/v2/rankings/osu/performance?cursor[page]={page}", headers=headers, timeout=5)
            if r.status_code == 200:
                for u in r.json()['ranking']: unique_candidates[u['user']['id']] = u
            time.sleep(0.1)
        except: pass

    # 2. HIGH/MID COUNTRIES (Pros & Normies)
    print(f"   Scanning {len(COUNTRIES_HIGH + COUNTRIES_MID)} High/Mid Countries...")
    for country in COUNTRIES_HIGH + COUNTRIES_MID:
        for page in [50, 100, 150, 200]: # Deep pages for Normies
            try:
                r = requests.get(f"https://osu.ppy.sh/api/v2/rankings/osu/performance?country={country}&cursor[page]={page}", headers=headers, timeout=5)
                if r.status_code == 200:
                    for u in r.json()['ranking']: unique_candidates[u['user']['id']] = u
                time.sleep(0.15)
            except: pass

    # 3. LOW DENSITY COUNTRIES (Beginners) - The "Bottom Ladder" Fix
    print(f"   Drilling Low-Density Countries for Beginners ({len(COUNTRIES_LOW)})...")
    for country in COUNTRIES_LOW:
        # We look deep (100-200) in weak countries to find the lowest ranks possible
        for page in [50, 100, 150, 200]: 
            try:
                r = requests.get(f"https://osu.ppy.sh/api/v2/rankings/osu/performance?country={country}&cursor[page]={page}", headers=headers, timeout=5)
                if r.status_code == 200:
                    for u in r.json()['ranking']: unique_candidates[u['user']['id']] = u
                time.sleep(0.15)
            except: pass

    # --- SAMPLING ---
    print(f"\n--- Phase 2: Stratifying {len(unique_candidates)} Candidates ---")
    final_ids = []
    all_users = list(unique_candidates.values())

    for label, criteria in TARGET_COUNTS.items():
        pool = [
            u['user']['id'] for u in all_users 
            if u.get('global_rank') and criteria['min'] <= u['global_rank'] <= criteria['max']
        ]
        
        # Sample
        count = min(criteria['target'], len(pool))
        if count > 0:
            selected = random.sample(pool, count)
            final_ids.extend(selected)
            print(f"   [{label}] Rank {criteria['min']}-{criteria['max']}: Pool {len(pool)} -> Kept {len(selected)}")
        else:
            print(f"   [{label}] WARNING: Pool is empty! (Rank {criteria['min']}-{criteria['max']})")

    return final_ids

# --- WORKER ---
async def worker(queue, session, results, pbar):
    while not queue.empty():
        user_id = await queue.get()
        data = await fetch_user_best(session, user_id)
        
        if data:
            map_tokens = []
            for d in data:
                mods_int = d.get('enabled_mods')
                mod_str = int_to_mod_string(int(mods_int) if mods_int else 0)
                map_tokens.append(f"{d['beatmap_id']}_{mod_str}")
            
            # Lower threshold to 3 to accept beginners
            if len(map_tokens) >= 3:
                results.append(map_tokens)
                pbar.write(f"[OK] User {user_id}: {len(map_tokens)} plays.")
        
        pbar.update(1)
        queue.task_done()
        await asyncio.sleep(0.1) 

async def main_scraper():
    target_ids = get_stratified_users()
    if not target_ids: return print("Error: No users found.")

    queue = asyncio.Queue()
    for uid in target_ids: queue.put_nowait(uid)

    results = []
    print(f"\n--- Phase 3: Scraping Scores for {len(target_ids)} Users ---")

    async with aiohttp.ClientSession() as session:
        pbar = tqdm(total=len(target_ids), desc="Fetching Profiles")
        tasks = [asyncio.create_task(worker(queue, session, results, pbar)) for _ in range(30)]
        await queue.join()
        for t in tasks: t.cancel()
        pbar.close()

    print(f"\nSUCCESS! Atlas contains {len(results)} profiles.")
    with open(OUTPUT_FILE, "w") as f: json.dump(results, f)

if __name__ == "__main__":
    import sys
    if sys.platform == 'win32': asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main_scraper())