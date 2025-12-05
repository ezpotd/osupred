from gensim.models import Word2Vec
import json
import logging
import os
import config

# Setup logging so you can monitor progress
logging.basicConfig(format='%(asctime)s : %(levelname)s : %(message)s', level=logging.INFO)

INPUT_FILE = os.path.join(config.DATA_DIR, "training_sentences.json")
MODEL_FILE = os.path.join(config.DATA_DIR, "osu_galaxy.model")

if not os.path.exists(INPUT_FILE):
    print("Error: Training data not found. Run Step 2.")
    exit()

print("Loading dataset...")
with open(INPUT_FILE, "r") as f:
    sentences = json.load(f)

print(f"--- Training Galaxy on {len(sentences)} user histories ---")
print("This will take 1-3 minutes. Look for 'EPOCH' logs.")

# PARAMETERS
# vector_size=64: The dimension of the final map vectors.
# window=15:  Connects maps played close together in the user's top list.
# min_count=5: Tokens must appear at least 5 times to be learned (quality filter).
model = Word2Vec(
    sentences=sentences, 
    vector_size=64, 
    window=15, 
    min_count=5, 
    workers=4, 
    epochs=15
)

model.save(MODEL_FILE)
print(f"SUCCESS! Model saved to {MODEL_FILE}")