File structure: config.py is ignored and is used for API keys and such. We use (fetch\_users -> fetch\_scores -> train) to get the base galaxy (associative training) down, then (backupgen -> backupgen2 -> topnmhdhr -> fixhdhr) to get reference maps to compare user plays to (physical training), then recommender.py contains the main script with a streamlit UI.

