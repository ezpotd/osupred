import asyncio
import aiohttp
import json
import os
import config
from tqdm.asyncio import tqdm

# --- INPUTS & OUTPUTS ---
# 1. The list of tokens to process
ATLAS_FILE = os.path.join(config.DATA_DIR, "training_sentences_atlas.json")
# 2. The static data we already fetched in Step 4A
CACHE_FILE = os.path.join(config.DATA_DIR, "v1_metadata_cache.json")
# 3. The final output database
FINAL_DB = os.path.join(config.DATA_DIR, "geometric_atlas.json")
# 4. The resume log
PARTIAL_LOG = os.path.join(config.DATA_DIR, "geometric_atlas_partial.jsonl")

# Concurrency: 5 is the hard limit for V2 calculation to avoid long timeouts
V2_SEMAPHORE = asyncio.Semaphore(5)

# --- MOD UTILS ---
def get_mod_int(mod_str):
    """Converts 'HDDT' string to integer bitmask."""
    flags = {"NF": 1, "EZ": 2, "HD": 8, "HR": 16, "SD": 32, "DT": 64, "RX": 128, "HT": 256, "NC": 512, "FL": 1024, "SO": 4096, "PF": 16384}
    return sum(flags[m] for m in flags.keys() if m in mod_str)

# --- AUTH MANAGER ---
class TokenManager:
    def __init__(self):
        self.token = None; self.headers = {}; self.lock = asyncio.Lock()
    async def refresh(self, session):
        async with self.lock:
            url = "https://osu.ppy.sh/oauth/token"
            data = {"client_id": config.CLIENT_ID, "client_secret": config.CLIENT_SECRET, "grant_type": "client_credentials", "scope": "public"}
            async with session.post(url, data=data) as resp:
                if resp.status == 200:
                    js = await resp.json()
                    self.token = js["access_token"]
                    self.headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json", "Content-Type": "application/json"}
                else: 
                    print(f"\n[FATAL] Auth Failed: {await resp.text()}")
                    exit()

# --- WORKER LOGIC ---
async def fetch_v2_calc(session, map_id, mods_int, tm):
    url = f"https://osu.ppy.sh/api/v2/beatmaps/{map_id}/attributes"
    payload = {"mods": mods_int, "ruleset_id": 0}
    
    for _ in range(3): # 3 Retries
        if not tm.headers: await tm.refresh(session)
        
        try:
            async with session.post(url, headers=tm.headers, json=payload) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    attrs = data['attributes']
                    return {
                        "modded_sr": attrs['star_rating'],
                        "aim_diff": attrs.get('aim_difficulty', 0.0),
                        "speed_diff": attrs.get('speed_difficulty', 0.0),
                        "stamina_diff": attrs.get('stamina_difficulty', 0.0)
                    }
                elif resp.status == 401:
                    await tm.refresh(session)
                    continue
                elif resp.status == 429:
                    await asyncio.sleep(2)
                    continue
                elif resp.status == 404:
                    return None # Map deleted
        except:
            await asyncio.sleep(1)
    return None

async def worker(queue, session, tm, v1_cache, pbar, partial_f, final_db):
    while not queue.empty():
        token = await queue.get()
        
        try:
            map_id, mod_str = token.split('_', 1)
        except:
            # Handle bad token format
            queue.task_done(); pbar.update(1); continue

        # 1. CHECK DEPENDENCY (V1 Data)
        if map_id not in v1_cache:
            tqdm.write(f"[SKIP] {token:<15} | Missing V1 Data (Unranked/Deleted)")
            queue.task_done(); pbar.update(1); continue

        v1_data = v1_cache[map_id]
        mods_int = get_mod_int(mod_str)

        # 2. FETCH V2 (Calculated)
        async with V2_SEMAPHORE:
            v2_data = await fetch_v2_calc(session, map_id, mods_int, tm)
            await asyncio.sleep(0.2) # Throttle

        if v2_data:
            # 3. MERGE & SAVE
            entry = {
                **v2_data, # Aim, Speed, SR
                "bpm": v1_data['bpm'], 
                "len": v1_data['len'], 
                "od": v1_data['od'],
                "title": v1_data['title']
            }
            
            final_db[token] = entry
            partial_f.write(json.dumps({token: entry}) + "\n")
            partial_f.flush()
            
            tqdm.write(f"[V2 OK] {token:<15} | SR: {entry['modded_sr']:.2f} | Aim: {entry['aim_diff']:.2f} | Spd: {entry['speed_diff']:.2f}")
        else:
            tqdm.write(f"[V2 FAIL] {token:<15} | API Error or Map Not Found")

        pbar.update(1); queue.task_done()

async def main():
    if not os.path.exists(CACHE_FILE): return print("Error: Run 4a first to build V1 cache.")
    
    # Load Data
    with open(CACHE_FILE, "r") as f: v1_cache = json.load(f)
    with open(ATLAS_FILE, "r") as f: raw_data = json.load(f)
    
    all_tokens = set(t for user in raw_data for t in user)
    
    # Load Resume
    final_db = {}
    if os.path.exists(PARTIAL_LOG):
        print("Loading partial progress...")
        with open(PARTIAL_LOG, "r") as f:
            for line in f: 
                try: final_db.update(json.loads(line)) 
                except: pass
        print(f"RESUME: Loaded {len(final_db)} completed maps.")

    todo = [t for t in all_tokens if t not in final_db]
    print(f"Remaining Workload: {len(todo)} tokens.")
    
    if not todo: 
        # If done, regen the final JSON just in case
        with open(FINAL_DB, "w") as f: json.dump(final_db, f)
        return print("All done! Run Step 5.")

    tm = TokenManager()
    queue = asyncio.Queue()
    for t in todo: queue.put_nowait(t)

    # Main Loop
    with open(PARTIAL_LOG, "a") as partial_f:
        async with aiohttp.ClientSession() as session:
            await tm.refresh(session)
            pbar = tqdm(total=len(todo), desc="Calculating Geometry")
            tasks = [asyncio.create_task(worker(queue, session, tm, v1_cache, pbar, partial_f, final_db)) for _ in range(15)]
            await queue.join()
            for t in tasks: t.cancel()
            pbar.close()

    print(f"Saving final DB with {len(final_db)} entries...")
    with open(FINAL_DB, "w") as f:
        json.dump(final_db, f)

if __name__ == "__main__":
    import sys
    if sys.platform == 'win32': asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())