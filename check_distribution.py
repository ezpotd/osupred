import json
import requests
import config
import time
import os
import random

INPUT_FILE = os.path.join(config.DATA_DIR, "target_users.json")

def get_user_rank(user_id):
    # Uses Legacy API for speed
    url = "https://osu.ppy.sh/api/get_user"
    params = {"k": config.LEGACY_API_KEY, "u": user_id, "type": "id"}
    try:
        r = requests.get(url, params=params)
        data = r.json()
        if data: return int(data[0]['pp_rank'])
    except: pass
    return None

def main():
    if not os.path.exists(INPUT_FILE): return print("No user list found.")

    with open(INPUT_FILE, "r") as f: all_ids = json.load(f)
    print(f"Total Users: {len(all_ids)}")
    
    # Sample 500 users to check distribution
    sample_ids = random.sample(all_ids, min(500, len(all_ids)))
    ranks = []
    
    print(f"Sampling {len(sample_ids)} users...")
    for i, uid in enumerate(sample_ids):
        rank = get_user_rank(uid)
        if rank: ranks.append(rank)
        if i % 50 == 0: print(f"Checked {i}...")
        time.sleep(0.1)

    # Report
    buckets = {
        "Top 10k (Gods)": 0,
        "10k-50k (Pros)": 0,
        "50k-100k (Semi-Pros)": 0,
        "100k-300k (Normies)": 0,
        "300k+ (Beginners)": 0
    }
    
    for r in ranks:
        if r <= 10000: buckets["Top 10k (Gods)"] += 1
        elif r <= 50000: buckets["10k-50k (Pros)"] += 1
        elif r <= 100000: buckets["50k-100k (Semi-Pros)"] += 1
        elif r <= 300000: buckets["100k-300k (Normies)"] += 1
        else: buckets["300k+ (Beginners)"] += 1

    print("\n--- DISTRIBUTION ---")
    for k, v in buckets.items():
        bar = "█" * int((v / len(ranks)) * 20)
        print(f"{k:<20} | {bar} {v} ({v/len(ranks)*100:.1f}%)")

if __name__ == "__main__":
    main()