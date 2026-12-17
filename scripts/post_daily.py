"""SafeDeen 24/7 GitHub Actions daily social poster using a single COMPOSIO_API_KEY."""
import datetime
import json
import os
from composio import Composio

QUEUE_FILE = "queue.json"
IG_ACCOUNT = "instagram_geront-ray"
IG_USER_ID = "26891715713836630"
FB_ACCOUNT = "facebook_veneer-carum"
FB_PAGE_ID = "1243162428874762"
YT_ACCOUNT = "youtube_solar-horror"
PIN_ACCOUNT = "pinterest_pulp-dirian"
PIN_BOARD_ID = "1136173880934334226"


def load_queue():
    if not os.path.exists(QUEUE_FILE):
        return []
    with open(QUEUE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_queue(data):
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def main():
    queue = load_queue()
    if not queue:
        print("No queue.json or empty queue; nothing to publish.")
        return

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

    client = Composio(api_key=os.environ["COMPOSIO_API_KEY"])
    results = {}

    # 1. Facebook Page
    fb = client.tools.execute(
        "FACEBOOK_CREATE_VIDEO_POST",
        arguments={
            "page_id": FB_PAGE_ID,
            "file_url": video_url,
            "title": item["title"],
            "description": item["caption"],
            "published": True,
        },
        connected_account_id=FB_ACCOUNT,
        dangerously_skip_version_check=True,
    )
    results["facebook"] = fb

    # 2. Instagram Reels
    ig_c = client.tools.execute(
        "INSTAGRAM_POST_IG_USER_MEDIA",
        arguments={
            "ig_user_id": IG_USER_ID,
            "media_type": "REELS",
            "video_url": video_url,
            "cover_url": cover_url,
            "caption": item["caption"],
            "share_to_feed": True,
        },
        connected_account_id=IG_ACCOUNT,
        dangerously_skip_version_check=True,
    )
    cid = (ig_c.get("data") or {}).get("id")
    if cid:
        ig_p = client.tools.execute(
            "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH",
            arguments={
                "ig_user_id": IG_USER_ID,
                "creation_id": cid,
                "max_wait_seconds": 120,
                "poll_interval_seconds": 5,
            },
            connected_account_id=IG_ACCOUNT,
            dangerously_skip_version_check=True,
        )
        results["instagram"] = ig_p
    else:
        results["instagram_error"] = ig_c

    # 3. YouTube Shorts
    yt_title = (item["title"][:88] + " #Shorts") if "#Shorts" not in item["title"] else item["title"][:100]
    yt = client.tools.execute(
        "YOUTUBE_UPLOAD_VIDEO",
        arguments={
            "title": yt_title,
            "description": item["caption"],
            "tags": ["SafeDeen", "MuslimParenting", "Quran", "Shorts"],
            "categoryId": "27",
            "privacyStatus": "public",
            "videoFilePath": item["video_relpath"],
        },
        connected_account_id=YT_ACCOUNT,
        dangerously_skip_version_check=True,
    )
    results["youtube"] = yt

    # 4. Pinterest Pin
    pin = client.tools.execute(
        "PINTEREST_CREATE_PIN",
        arguments={
            "board_id": PIN_BOARD_ID,
            "title": item["title"][:100],
            "description": item["caption"][:740],
            "link": "https://safedeen.com",
            "media_source": {"source_type": "image_url", "url": cover_url},
        },
        connected_account_id=PIN_ACCOUNT,
        dangerously_skip_version_check=True,
    )
    results["pinterest"] = pin

    item["status"] = "published"
    item["published_date"] = today
    item["results"] = results
    save_queue(queue)
    print("Published:", item["slug"])


if __name__ == "__main__":
    main()
