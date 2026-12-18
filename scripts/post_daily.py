"""SafeDeen 24/7 GitHub Actions daily social poster using a single COMPOSIO_API_KEY."""
import datetime
import json
import os
import sys
import requests
from composio import Composio

QUEUE_FILE = "queue.json"
IG_ACCOUNT = "instagram_geront-ray"
IG_USER_ID = "26891715713836630"
FB_ACCOUNT = "facebook_veneer-carum"
FB_PAGE_ID = "1243162428874762"
YT_ACCOUNT = "youtube_solar-horror"
PIN_ACCOUNT = "pinterest_pulp-dirian"
PIN_BOARD_ID = "1136173880934334226"

MAX_PER_RUN = 3
RETENTION_DAYS = 5


def load_queue():
    if not os.path.exists(QUEUE_FILE):
        return []
    with open(QUEUE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_queue(data):
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def delete_github_media_file(media_repo: str, relpath: str, token: str) -> bool:
    if not relpath or not token:
        return False
    api_url = f"https://api.github.com/repos/{media_repo}/contents/{relpath}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    r = requests.get(api_url, headers=headers, timeout=30)
    if r.status_code == 404:
        return True
    if not r.ok:
        print(f"Cleanup GET failed for {relpath}: {r.status_code} {r.text[:200]}")
        return False
    sha = r.json().get("sha")
    if not sha:
        return False
    d = requests.delete(
        api_url,
        headers=headers,
        json={"message": f"chore: auto-delete expired media ({relpath})", "sha": sha, "branch": "main"},
        timeout=30,
    )
    if d.ok:
        print(f"Deleted expired media: {relpath}")
        return True
    print(f"Cleanup DELETE failed for {relpath}: {d.status_code} {d.text[:200]}")
    return False


def cleanup_expired_media(queue: list, today_str: str, media_repo: str) -> bool:
    token = os.environ.get("MEDIA_GH_TOKEN", "").strip()
    if not token:
        print("MEDIA_GH_TOKEN not set; skipping 5-day media cleanup.")
        return False

    today_dt = datetime.date.fromisoformat(today_str)
    changed = False
    for item in queue:
        if item.get("status") != "published" or item.get("media_deleted"):
            continue
        pub_str = item.get("published_date")
        if not pub_str:
            continue
        try:
            pub_dt = datetime.date.fromisoformat(pub_str[:10])
        except ValueError:
            continue
        if (today_dt - pub_dt).days < RETENTION_DAYS:
            continue

        ok_v = delete_github_media_file(media_repo, item.get("video_relpath", ""), token)
        ok_p = True
        if item.get("poster_relpath"):
            ok_p = delete_github_media_file(media_repo, item["poster_relpath"], token)
        if ok_v and ok_p:
            item["media_deleted"] = True
            item["media_deleted_date"] = today_str
            changed = True
    return changed


def publish_item(client: Composio, item: dict, raw_base: str, today: str) -> bool:
    video_url = f"{raw_base}/{item['video_relpath']}"
    cover_url = f"{raw_base}/{item['poster_relpath']}" if item.get("poster_relpath") else None
    results = {}

    # 1. Facebook Page
    try:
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
    except Exception as exc:
        results["facebook_error"] = str(exc)

    # 2. Instagram Reels
    try:
        ig_args = {
            "ig_user_id": IG_USER_ID,
            "media_type": "REELS",
            "video_url": video_url,
            "caption": item["caption"],
            "share_to_feed": True,
        }
        if cover_url:
            ig_args["cover_url"] = cover_url
        ig_c = client.tools.execute(
            "INSTAGRAM_POST_IG_USER_MEDIA",
            arguments=ig_args,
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
    except Exception as exc:
        results["instagram_error"] = str(exc)

    # 3. YouTube Shorts (download MP4 locally for upload)
    tmp_mp4 = f"/tmp/{item['slug']}.mp4"
    try:
        r = requests.get(video_url, timeout=120)
        r.raise_for_status()
        with open(tmp_mp4, "wb") as f:
            f.write(r.content)

        yt_title = (item["title"][:88] + " #Shorts") if "#Shorts" not in item["title"] else item["title"][:100]
        yt = client.tools.execute(
            "YOUTUBE_UPLOAD_VIDEO",
            arguments={
                "title": yt_title,
                "description": item["caption"],
                "tags": ["SafeDeen", "MuslimParenting", "Quran", "Shorts"],
                "categoryId": "27",
                "privacyStatus": "public",
                "videoFilePath": tmp_mp4,
            },
            connected_account_id=YT_ACCOUNT,
            dangerously_skip_version_check=True,
        )
        results["youtube"] = yt
    except Exception as exc:
        results["youtube_error"] = str(exc)
    finally:
        if os.path.exists(tmp_mp4):
            os.remove(tmp_mp4)

    # 4. Pinterest Pin
    if cover_url:
        try:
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
        except Exception as exc:
            results["pinterest_error"] = str(exc)

    print("Item:", item["slug"])
    print("Results:", json.dumps(results, indent=2, ensure_ascii=False))
    succeeded = any(k in results for k in ("facebook", "instagram", "youtube", "pinterest"))
    if succeeded:
        item["status"] = "published"
        item["published_date"] = today
        item["results"] = results
    else:
        item["last_error_date"] = today
        item["last_results"] = results
    return succeeded


def main():
    queue = load_queue()
    if not queue:
        print("No queue.json or empty queue; nothing to publish.")
        return

    today = (datetime.datetime.utcnow() + datetime.timedelta(hours=8)).strftime("%Y-%m-%d")
    media_repo = os.environ.get("MEDIA_REPO", "Malaysia-digital/safedeen-media")
    raw_base = f"https://raw.githubusercontent.com/{media_repo}/main"
    force_one = os.environ.get("FORCE_ONE", "").lower() == "true"

    changed = cleanup_expired_media(queue, today, media_repo)

    due = [x for x in queue if x.get("status") == "pending" and x.get("target_date", today) <= today]
    if not due and force_one:
        pending = [x for x in queue if x.get("status") == "pending"]
        if pending:
            due = [pending[0]]
            print(f"FORCE_ONE enabled: testing next pending item {pending[0]['id']} ({pending[0]['slug']})")

    if not due:
        print(f"No due pending items for {today}.")
        if changed:
            save_queue(queue)
        return

    client = Composio(api_key=os.environ["COMPOSIO_API_KEY"])
    all_failed = True
    for item in due[:MAX_PER_RUN]:
        if publish_item(client, item, raw_base, today):
            all_failed = False
        changed = True

    if changed:
        save_queue(queue)

    if all_failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
