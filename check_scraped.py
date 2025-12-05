import json
import requests
import config
import time
import os
import random

INPUT_FILE = os.path.join(config.DATA_DIR, "target_users.json")
LOG_FILE = os.path.join(config.DATA_DIR, "scraped_users_log.txt") # New Filter Source

def get_user_rank(user_id):
    # Uses Legacy API for rank check
    url = "https://osu.ppy.sh/api/get_user"
    params = {"k": config.LEGACY_API_KEY, "u": user_id, "type": "id"}
    try:
        r = requests.get(url, params=params)
        data = r.json()
        if data: return int(data[0]['pp_rank'])
    except: pass
    return None

def main():
    if not os.path.exists(INPUT_FILE) or not os.path.exists(LOG_FILE):
        print("Error: Missing user list (target_users.json) or log file (scraped_users_log.txt). Run steps 1 and 2.")
        return

    # 1. LOAD THE VALIDATED USER IDs
    # Load all IDs that were successfully scraped by Step 2
    with open(LOG_FILE, "r") as f:
        # Load all IDs and convert them to integers for accuracy
        valid_scraped_ids = [int(line.strip()) for line in f if line.strip().isdigit()]

    print(f"--- Analyzing {len(valid_scraped_ids)} Valid Profiles ---")
    
    # 2. SAMPLE
    # Sample 500 users from the successful pool
    sample_size = 500
    sample_ids = random.sample(valid_scraped_ids, min(sample_size, len(valid_scraped_ids)))
    
    ranks = []
    print(f"Sampling {len(sample_ids)} users to check rank distribution...")
    
    for i, uid in enumerate(sample_ids):
        rank = get_user_rank(uid)
        if rank: ranks.append(rank)
        
        if i % 50 == 0:
            print(f"Checked {i}/{len(sample_ids)}...")
        time.sleep(0.1) 

    # --- THE REPORT ---
    ranks.sort()
    buckets = {
        "Top 10k (Gods)": 0,
        "10k - 50k (Pros)": 0,
        "50k - 100k (Semi-Pros)": 0,
        "100k - 300k (Active Normies)": 0,
        "300k+ (Beginners)": 0
    }
    
    for r in ranks:
        if r <= 10000: buckets["Top 10k (Gods)"] += 1
        elif r <= 50000: buckets["10k - 50k (Pros)"] += 1
        elif r <= 100000: buckets["50k - 100k (Semi-Pros)"] += 1
        elif r <= 300000: buckets["100k - 300k (Active Normies)"] += 1
        else: buckets["300k+ (Beginners)"] += 1

    print("\n--- DISTRIBUTION REPORT (Filtered) ---")
    print(f"{'RANK RANGE':<30} | {'COUNT':<5} | {'PERCENT'}")
    print("-" * 50)
    
    for name, count in buckets.items():
        percent = (count / len(ranks)) * 100
        print(f"{name:<30} | {count:<5} | {percent:.1f}%")
        
    print("-" * 50)

if __name__ == "__main__":
    main()