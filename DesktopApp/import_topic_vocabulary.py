
"""Import one topic dataset into the FastAPI backend.

Run from DesktopApp:
    python import_topic_vocabulary.py business

Each data module must expose:
    TOPIC_NAME
    WORDS
"""

import argparse
import importlib
import requests


BASE_URL = "http://127.0.0.1:8000"
PAGE_SIZE = 100


def extract_list(payload):
    """Extract a list from common API response formats."""
    if isinstance(payload, list):
        return payload

    if isinstance(payload, dict):
        for key in ("items", "data", "results", "topics", "vocabulary"):
            if isinstance(payload.get(key), list):
                return payload[key]

    return []


def normalize_word(word):
    return str(word).strip().casefold()



def login(base_url):
    """Log in and return the authorization header."""
    email = input("Email: ").strip()
    password = input("Password: ").strip()

    response = requests.post(
        f"{base_url}/auth/login",
        json={"email": email, "password": password},
        timeout=20,
    )

    if response.status_code == 422:
        response = requests.post(
            f"{base_url}/auth/login",
            data={"username": email, "password": password},
            timeout=20,
        )

    if response.status_code == 401:
        raise RuntimeError(
            "Dang nhap that bai. Hay kiem tra email va mat khau."
        )

    response.raise_for_status()

    token = response.json().get("access_token")

    if not token:
        raise RuntimeError(
            "Khong nhan duoc access_token tu API dang nhap."
        )

    print("Dang nhap thanh cong!")

    return {"Authorization": f"Bearer {token}"}

def get_or_create_topic(base_url, headers, topic_name):
    """Find the topic or create it if it does not exist."""
    response = requests.get(
        f"{base_url}/topics/",
        headers=headers,
        timeout=20,
    )
    response.raise_for_status()

    topics = extract_list(response.json())

    topic = next(
        (
            item for item in topics
            if str(item.get("name", "")).strip().casefold()
            == topic_name.strip().casefold()
        ),
        None,
    )

    if topic:
        print(f"Da tim thay chu de: {topic_name} (ID: {topic['id']})")
        return topic["id"]

    response = requests.post(
        f"{base_url}/topics/",
        json={
            "name": topic_name,
            "description": f"Practical English vocabulary: {topic_name}.",
        },
        headers=headers,
        timeout=20,
    )
    response.raise_for_status()

    topic = response.json()
    print(f"Da tao chu de: {topic_name} (ID: {topic['id']})")

    return topic["id"]


def load_existing_vocabulary(base_url, headers):
    """Load all vocabulary and its associated topic IDs."""
    vocabulary_map = {}
    skip = 0

    while True:
        response = requests.get(
            f"{base_url}/vocabulary/",
            params={
                "skip": skip,
                "limit": PAGE_SIZE,
            },
            headers=headers,
            timeout=20,
        )
        response.raise_for_status()

        page = extract_list(response.json())

        for item in page:
            if not isinstance(item, dict) or not item.get("word"):
                continue

            key = normalize_word(item["word"])

            topic_ids = set(item.get("topic_ids") or [])

            # Backward compatibility with older API responses.
            if item.get("topic_id") is not None:
                topic_ids.add(item["topic_id"])

            if key not in vocabulary_map:
                vocabulary_map[key] = {
                    "topic_ids": topic_ids
                }
            else:
                vocabulary_map[key]["topic_ids"].update(topic_ids)

        if len(page) < PAGE_SIZE:
            break

        skip += PAGE_SIZE

    return vocabulary_map


def import_topic(base_url, headers, topic_id, words, vocabulary_map):
    """Create new words or link existing words to this topic."""
    created = 0
    linked = 0
    skipped = 0
    failed = 0

    for index, row in enumerate(words, start=1):
        if len(row) != 6:
            print(f"INVALID row {index}: {row!r}")
            failed += 1
            continue

        word, phonetic, pos, meaning, example, translation = row

        key = normalize_word(word)

        if not key:
            print(f"INVALID empty word at row {index}")
            failed += 1
            continue

        current = vocabulary_map.get(key)

        # The word already belongs to this topic.
        if current and topic_id in current["topic_ids"]:
            skipped += 1
            continue

        payload = {
            "word": str(word).strip(),
            "phonetic": phonetic,
            "part_of_speech": pos,
            "meaning": meaning,
            "example": example,
            "example_meaning": translation,
            "audio_url": None,
            "topic_ids": [topic_id],
        }

        try:
            response = requests.post(
                f"{base_url}/vocabulary/",
                json=payload,
                headers=headers,
                timeout=20,
            )

            response.raise_for_status()

            if current is None:
                created += 1
                vocabulary_map[key] = {
                    "topic_ids": {topic_id}
                }
            else:
                linked += 1
                current["topic_ids"].add(topic_id)

            print(f"OK: {word}")

        except requests.RequestException as exc:
            print(f"FAILED: {word} | {exc}")
            failed += 1

    return created, linked, skipped, failed


def main():
    parser = argparse.ArgumentParser(
        description="Import vocabulary from one topic data file."
    )

    parser.add_argument(
        "topic",
        help="Data filename without .py, for example: business",
    )

    parser.add_argument(
        "--base-url",
        default=BASE_URL,
    )

    args = parser.parse_args()

    try:
        module = importlib.import_module(
            f"vocabulary_data.{args.topic}"
        )
    except ModuleNotFoundError:
        raise SystemExit(
            f"Khong tim thay file vocabulary_data/{args.topic}.py"
        )

    topic_name = module.TOPIC_NAME
    words = module.WORDS

    print("=" * 55)
    print(f"TOPIC: {topic_name}")
    print(f"WORDS IN FILE: {len(words)}")
    print("=" * 55)

    headers = login(args.base_url)

    topic_id = get_or_create_topic(
        args.base_url,
        headers,
        topic_name,
    )

    print("\nDang tai du lieu tu co so du lieu...")
    vocabulary_map = load_existing_vocabulary(
        args.base_url,
        headers,
    )

    print(f"Da doc {len(vocabulary_map)} tu hien co.")
    print("\nBat dau nhap va lien ket tu vung...\n")

    created, linked, skipped, failed = import_topic(
        args.base_url,
        headers,
        topic_id,
        words,
        vocabulary_map,
    )

    print("\n" + "=" * 55)
    print(f"CHU DE: {topic_name}")
    print(f"SO TU TRONG FILE: {len(words)}")
    print(f"TAO TU MOI: {created}")
    print(f"LIEN KET TU DA CO: {linked}")
    print(f"DA THUOC CHU DE - BO QUA: {skipped}")
    print(f"LOI: {failed}")
    print("=" * 55)


if __name__ == "__main__":
    main()
