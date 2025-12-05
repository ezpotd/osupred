import asyncio
import aiohttp
import json
import os
import config
from tqdm.asyncio import tqdm

# INPUT: Raw tokens
INPUT_FILE = os.path.join(config.DATA_DIR, "training_sentences_atlas.json")
# OUTPUT: Static data cache
CACHE_FILE = os.path.join(config.DATA_DIR, "v1_metadata_cache.json")

# Concurrency: 15 workers is safe for V1
V1_SEMAPHORE = asyncio.Semaphore(15)

async def fetch_v1_static(session, map_id):
    """Fetches V1 data. Prints the URL if it fails."""
    
    # 1. CLEAN THE ID (Crucial fix)
    clean_id = str(map_id).strip()
    
    # 2. RELAXED PARAMS (Removed m=0 to prevent server-side filtering)
    params = {"k": config.LEGACY_API_KEY, "b": clean_id}
    
    try:
        async with session.get("https://osu.ppy.sh/api/get_beatmaps", params=params) as resp:
            if resp.status == 200:
                data = await resp.json()
                
                # If API returns empty list [], it means map not found
                if not data:
                    # DEBUG: Print the URL so you can verify it yourself
                    # tqdm.write(f"[DEBUG FAIL] Empty response. Check: {resp.url}")
                    return None
                
                # Check the first result
                m = data[0]
                
                # 3. CLIENT-SIDE FILTER (Safer)
                if m['mode'] == '0':
                    return {
                        "id": m['beatmap_id'],
                        "title": f"{m['artist']} - {m['title']} [{m['version']}]",
                        "bpm": float(m['bpm']),
                        "len": int(m['total_length']),
                        "od": float(m['diff_overall'])
                    }
                else:
                    # Map exists but is not Standard osu!
                    # tqdm.write(f"[SKIP] ID {clean_id} is mode {m['mode']}")
                    return None
            elif resp.status == 401:
                tqdm.write(f"[FATAL] API Key Invalid! URL: {resp.url}")
                exit()
    except Exception as e:
        tqdm.write(f"[NET ERROR] {e}")
    return None

async def worker(queue, session, cache, pbar):
    while not queue.empty():
        map_id = await queue.get()
        
        async with V1_SEMAPHORE:
            data = await fetch_v1_static(session, map_id)
            await asyncio.sleep(0.05) 
            
        if data:
            cache[data['id']] = data
            # SUCCESS LOG
            tqdm.write(f"[OK] {data['title'][:45]}...")
        else:
            # FAILURE LOG
            # tqdm.write(f"[FAIL] {map_id} not found/unranked.")
            pass
            
        pbar.update(1)
        queue.task_done()

async def main():
    if not os.path.exists(INPUT_FILE): return print("Error: Atlas data missing.")
    
    with open(INPUT_FILE, "r") as f: raw_data = json.load(f)
    
    # Clean ID extraction
    unique_map_ids = set()
    for user_history in raw_data:
        for token in user_history:
            try:
                # Split "12345_HDDT" -> "12345"
                mid = token.split('_')[0]
                unique_map_ids.add(mid)
            except: pass
            
    unique_map_ids = list(unique_map_ids)
    print(f"Found {len(unique_map_ids)} unique maps to index.")
    
    v1_cache = {}
    queue = asyncio.Queue()
    for mid in unique_map_ids: queue.put_nowait(mid)

    async with aiohttp.ClientSession() as session:
        pbar = tqdm(total=len(unique_map_ids), desc="V1 Indexing")
        tasks = [asyncio.create_task(worker(queue, session, v1_cache, pbar)) for _ in range(15)]
        await queue.join()
        for t in tasks: t.cancel()
        pbar.close()

    print(f"\nSUCCESS! Cached {len(v1_cache)} maps. Saving to {CACHE_FILE}")
    with open(CACHE_FILE, "w") as f: json.dump(v1_cache, f)

if __name__ == "__main__":
    import sys
    if sys.platform == 'win32': asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())