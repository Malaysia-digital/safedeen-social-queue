"""SafeDeen 24/7 GitHub Actions daily social poster (IG Reels, FB Page, YouTube Shorts)."""
import datetime
import json
import os
import time
import requests
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

QUEUE_FILE = "queue.json"


def load_queue():
    with open(QUEUE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_queue(data):
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def post_instagram(video_url, cover_url, caption):
    ig_id = os.environ["IG_USER_ID"]
    token = os.environ["IG_ACCESS_TOKEN"]
    r = requests.post(
        f"https://graph.instagram.com/v21.0/{ig_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "cover_url": cover_url,
            "caption": caption,
            "share_to_feed": "true",
            "access_token": token,
        },
        timeout=60,
    )
    r.raise_for_status()
    cid = r.json()["id"]
    for _ in range(24):
        st = requests.get(
            f"https://graph.instagram.com/v21.0/{cid}",
            params={"fields": "status_code", "access_token": token},
            timeout=30,
        ).json()
        if st.get("status_code") == "FINISHED":
            break
        time.sleep(5)
    pub = requests.post(
        f"https://graph.instagram.com/v21.0/{ig_id}/media_publish",
        data={"creation_id": cid, "access_token": token},
        timeout=60,
    )
    pub.raise_for_status()
    return pub.json()["id"]


def post_facebook(video_url, title, description):
    page_id = os.environ["FB_PAGE_ID"]
    token = os.environ["FB_PAGE_TOKEN"]
    r = requests.post(
        f"https://graph.facebook.com/v21.0/{page_id}/videos",
        data={"file_url": video_url, "title": title, "description": description, "access_token": token},
        timeout=90,
    )
    r.raise_for_status()
    return r.json()["id"]


def post_youtube(video_path, title, description):
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    yt = build("youtube", "v3", credentials=creds)
    yt_title = (title[:88] + " #Shorts") if "#Shorts" not in title else title[:100]
    body = {
        "snippet": {
            "title": yt_title,
            "description": description,
            "tags": ["SafeDeen", "MuslimParenting", "Quran", "Shorts"],
            "categoryId": "27",
        },
        "status": {"privacyStatus": "public"},
    }
    media = MediaFileUpload(video_path, mimetype="video/mp4", resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def main():
    queue = load_queue()
    today = (datetime.datetime.utcnow() + datetime.timedelta(hours=8)).strftime("%Y-%m-%d")
    pending = [x for x in queue if x.get("status") == "pending" and x.get("target_date", today) <= today]
    if not pending:
        pending = [x for x in queue if x.get("status") == "pending"]
    if not pending:
        print("No pending items in queue.json")
        return

    item = pending[0]
    owner = os.environ["REPO_OWNER"]
    repo = os.environ["REPO_NAME"]
    raw_base = f"https://raw.githubusercontent.com/{owner}/{repo}/main"
    video_url = f"{raw_base}/{item['video_relpath']}"
    cover_url = f"{raw_base}/{item['poster_relpath']}"

    results = {}
    if os.environ.get("IG_ACCESS_TOKEN"):
        results["instagram_id"] = post_instagram(video_url, cover_url, item["caption"])
    if os.environ.get("FB_PAGE_TOKEN"):
        results["facebook_id"] = post_facebook(video_url, item["title"], item["caption"])
    if os.environ.get("YT_REFRESH_TOKEN"):
        results["youtube_id"] = post_youtube(item["video_relpath"], item["title"], item["caption"])

    item["status"] = "published"
    item["published_date"] = today
    item["results"] = results
    save_queue(queue)
    print("Published:", item["slug"], results)


if __name__ == "__main__":
    main()
