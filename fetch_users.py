import requests
import json
import time
import os
import config

OUTPUT_FILE = os.path.join(config.DATA_DIR, "target_users.json")

# EXPANDED SEARCH: We scan more pages to find ~15k users
PAGES = [1, 5, 10, 15, 20, 30, 40, 50, 60, 75, 90, 100, 125, 150, 175, 200]

COUNTRIES = [
    "US", "KR", "JP", "RU", "DE", "FR", "PL", "BR", "GB", "ID", 
    "ES", "UA", "TR", "CA", "PH", "VN", "IT", "SE", "NL", "AU",
    "TW", "MY", "CL", "FI", "NO", "DK", "NZ", "SG", "CZ", "RO"
]

def get_token():
    url = "https://osu.ppy.sh/oauth/token"
    data = {
        "client_id": config.CLIENT_ID,
        "client_secret": config.CLIENT_SECRET,
        "grant_type": "client_credentials",
        "scope": "public"
    }
    r = requests.post(url, data=data)
    if r.status_code != 200:
        print("Auth Error. Check config.")
        exit()
    return r.json()["access_token"]

def main():
    # 1. LOAD EXISTING PROGRESS
    unique_ids = set()
    if os.path.exists(OUTPUT_FILE):
        with open(OUTPUT_FILE, "r") as f:
            existing_list = json.load(f)
            unique_ids = set(existing_list)
            print(f"Loaded {len(unique_ids)} existing users. Searching for more...")
    else:
        print("No existing file found. Starting fresh.")

    token = get_token()
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    
    # 2. SCAN FOR NEW USERS
    for country in COUNTRIES:
        print(f"Scanning {country}...")
        for page in PAGES:
            url = f"https://osu.ppy.sh/api/v2/rankings/osu/performance?country={country}&cursor[page]={page}"
            try:
                r = requests.get(url, headers=headers)
                if r.status_code == 200:
                    data = r.json()
                    for item in data['ranking']:
                        # Same Filter: Active & Established
                        if item['play_count'] > 1000 and item['pp'] > 200:
                            unique_ids.add(item['user']['id'])
                elif r.status_code == 429:
                    time.sleep(2)
            except:
                pass
            time.sleep(0.4) 

    # 3. SAVE COMBINED LIST
    final_list = list(unique_ids)
    print(f"\nDONE! Total Users: {len(final_list)} (Added {len(final_list) - len(existing_list)} new)")
    with open(OUTPUT_FILE, "w") as f:
        json.dump(final_list, f)

if __name__ == "__main__":
    main()