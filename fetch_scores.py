import asyncio
import aiohttp
import json
import os
import config
from tqdm.asyncio import tqdm

# Input/Output Files
INPUT_FILE = os.path.join(config.DATA_DIR, "target_users.json")
OUTPUT_FILE = os.path.join(config.DATA_DIR, "training_sentences.json")
LOG_FILE = os.path.join(config.DATA_DIR, "scraped_users_log.txt") 

# --- MOD BITMASK MAPPING (Difficulty-Altering Mods ONLY) ---
COMPETITIVE_MODS = {
    # Flag: Mod Name
    2: "EZ", 
    8: "HD", 
    16: "HR", 
    64: "DT", 
    256: "HT",
    1024: "FL",
}

def int_to_mod_string(mods_int):
    """
    Converts the integer bitmask into a sorted mod token string, ignoring difficulty-neutral mods.
    """
    if mods_int == 0:
        return "NM" # No Mods
        
    active_mods = []
    
    # 1. HANDLE NC (512) and Replace DT (64)
    if mods_int & 512:
        active_mods.append("DT") 
        mods_int &= ~512         
        mods_int &= ~64          
    
    # 2. CHECK REMAINING COMPETITIVE MODS
    for flag, name in COMPETITIVE_MODS.items():
        if mods_int & flag:
            active_mods.append(name)
            
    # 3. SORT AND COMBINE
    return "".join(sorted(active_mods))

# --- ASYNC WORKER LOGIC ---

async def fetch_user_best(session, user_id):
    url = "https://osu.ppy.sh/api/get_user_best"
    params = {"k": config.LEGACY_API_KEY, "u": user_id, "limit": 100, "type": "id"}
    try:
        async with session.get(url, params=params) as resp:
            if resp.status == 200:
                return await resp.json()
            elif resp.status == 429:
                await asyncio.sleep(2)
                return None
    except:
        return None
    return None

async def worker(queue, session, results, pbar, done_ids):
    while not queue.empty():
        user_id = await queue.get()
        
        # --- RESUME CHECK: Skip already finished users ---
        if str(user_id) in done_ids:
            queue.task_done()
            pbar.update(1)
            continue
            
        data = await fetch_user_best(session, user_id)
        
        if data:
            try:
                map_tokens = []
                for d in data:
                    # --- CRITICAL FIX: Ensure 'enabled_mods' is an integer ---
                    raw_mods = d.get('enabled_mods')
                    try:
                        # Convert string "16" to integer 16, or default to 0 if None
                        mods_int = int(raw_mods) if raw_mods is not None else 0
                    except ValueError:
                        # Fallback for unexpected non-integer string data
                        mods_int = 0
                    
                    # Tokenization
                    mod_str = int_to_mod_string(mods_int)
                    token = f"{d['beatmap_id']}_{mod_str}" 
                    map_tokens.append(token)
                    
                # DATA QUALITY FILTER: Only save profiles with enough data
                if len(map_tokens) > 10: 
                    results.append(map_tokens)
                    
                    # Log success for resume feature
                    with open(LOG_FILE, "a") as f:
                        f.write(f"{user_id}\n")
                
            except Exception as e:
                # Log the crash point but continue the process
                print(f"\nCRASH DEBUG: Error processing user {user_id}. Message: {e}")
                # Mark as 'done' to prevent infinite loop on bad data
                with open(LOG_FILE, "a") as f:
                    f.write(f"{user_id}\n")
        
        pbar.update(1)
        queue.task_done()
        await asyncio.sleep(0.15) 

async def main():
    if not os.path.exists(INPUT_FILE):
        print("Error: target_users.json not found. Run Step 1 first!")
        return

    # Load targets and resume state
    with open(INPUT_FILE, "r") as f: target_ids = json.load(f)
    
    results = []
    if os.path.exists(OUTPUT_FILE):
        with open(OUTPUT_FILE, "r") as f: results = json.load(f)

    done_ids = set()
    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r") as f:
            done_ids = set(line.strip() for line in f)

    queue = asyncio.Queue()
    for uid in target_ids: queue.put_nowait(uid)

    print(f"--- STARTING FINAL SCORE SCRAPE ---")
    print(f"Total Targets: {len(target_ids)}. Skipping {len(done_ids)} completed profiles.")

    try:
        async with aiohttp.ClientSession() as session:
            pbar = tqdm(total=len(target_ids), desc="Scraping Profiles", initial=len(done_ids), unit="user")
            
            tasks = [asyncio.create_task(worker(queue, session, results, pbar, done_ids)) for _ in range(30)]
            await queue.join()
            for t in tasks: t.cancel()
            pbar.close()
            
    except KeyboardInterrupt:
        print("\nStopping early... Saving progress.")

    # Final Save
    print(f"Finalizing data. Scraped {len(results)} total valid profiles.")
    with open(OUTPUT_FILE, "w") as f:
        json.dump(results, f)

if __name__ == "__main__":
    # Ensure Windows compatibility for asyncio
    import sys
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())