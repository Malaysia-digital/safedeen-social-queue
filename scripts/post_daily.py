"""SafeDeen 24/7 GitHub Actions daily social poster using Composio MCP (ck_* consumer key)."""
import datetime
import json
import os
import re
import sys
import requests

QUEUE_FILE = "queue.json"
MCP_URL = "https://connect.composio.dev/mcp"

IG_ACCOUNT = "instagram_levi-cot"
IG_USER_ID = "26891715713836630"
FB_ACCOUNT = "facebook_shiite-amhar"
FB_PAGE_ID = "1243162428874762"
YT_ACCOUNT = "youtube_chair-cheap"
PIN_ACCOUNT = "pinterest_enrich-savoy"
PIN_BOARD_ID = "1136173880934334226"

MAX_PER_RUN = 1
RETENTION_DAYS = 5


def build_meta_caption(raw_caption: str) -> str:
    """Clean outbound URLs and #Shorts tags for Meta (FB/IG) organic reach."""
    text = re.sub(r"\(\s*https?://[^\s)]+\s*\)", "", raw_caption)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\bSafeDeen\.com\b", "SafeDeen", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*#Shorts\b", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    cta = "Save this & share it with another Muslim parent!"
    if "share" not in text.lower() and "save" not in text.lower():
        text = f"{text}\n\n{cta}"
    return text


def clean_meta_title(raw_title: str) -> str:
    """Remove #Shorts from titles used on Facebook."""
    return re.sub(r"\s*#Shorts\b", "", raw_title, flags=re.IGNORECASE).strip()


def load_queue():
    if not os.path.exists(QUEUE_FILE):
        return []
    with open(QUEUE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_queue(data):
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def call_composio_mcp(api_key: str, tool_name: str, arguments: dict, timeout: int = 120) -> dict:
    headers = {
        "x-consumer-api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }
    r = requests.post(MCP_URL, headers=headers, json=payload, timeout=timeout)
    r.raise_for_status()

    rpc_res = None
    match = re.search(r"data:\s*(\{.*\})", r.text, re.DOTALL)
    if match:
        candidate = match.group(1).strip()
        try:
            rpc_res = json.loads(candidate)
        except Exception:
            for part in candidate.split("\n\nevent:"):
                try:
                    rpc_res = json.loads(part.strip())
                    break
                except Exception:
                    pass
    if rpc_res is None:
        for line in r.text.splitlines():
            line = line.strip()
            if line.startswith("data:"):
                try:
                    rpc_res = json.loads(line[5:].strip())
                    break
                except Exception:
                    pass
    if rpc_res is None:
        rpc_res = r.json()

    if "error" in rpc_res:
        raise RuntimeError(f"Composio MCP error: {rpc_res['error']}")
    text = rpc_res["result"]["content"][0]["text"]
    return json.loads(text)


def exec_tool(api_key: str, tool_slug: str, account: str, arguments: dict, thought: str) -> dict:
    res = call_composio_mcp(
        api_key,
        "COMPOSIO_MULTI_EXECUTE_TOOL",
        {
            "sync_response_to_workbench": False,
            "thought": thought,
            "tools": [{"tool_slug": tool_slug, "account": account, "arguments": arguments}],
        },
        timeout=150,
    )
    results = (res.get("data") or {}).get("results") or []
    if not results:
        raise RuntimeError(f"Empty results from Composio: {json.dumps(res)[:500]}")
    first = results[0]
    if "response" in first:
        return first["response"]
    raise RuntimeError(f"Tool error ({tool_slug}): {json.dumps(first)[:500]}")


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


def publish_item(api_key: str, item: dict, raw_base: str, today: str) -> bool:
    video_url = f"{raw_base}/{item['video_relpath']}"
    cover_url = f"{raw_base}/{item['poster_relpath']}" if item.get("poster_relpath") else None
    meta_caption = build_meta_caption(item["caption"])
    meta_title = clean_meta_title(item["title"])
    results = {}

    # 1. Facebook Page Reel
    try:
        fb = exec_tool(
            api_key,
            "FACEBOOK_PUBLISH_PAGE_REEL",
            FB_ACCOUNT,
            {
                "page_id": FB_PAGE_ID,
                "file_url": video_url,
                "title": meta_title,
                "description": meta_caption,
                "video_state": "PUBLISHED",
            },
            "Publish scheduled SafeDeen Reel to Facebook Page.",
        )
        if fb.get("successful") is False:
            results["facebook_error"] = fb
        else:
            results["facebook"] = fb
    except Exception as exc:
        results["facebook_error"] = str(exc)

    # 2. Instagram Reels
    try:
        ig_args = {
            "ig_user_id": IG_USER_ID,
            "media_type": "REELS",
            "video_url": video_url,
            "caption": meta_caption,
            "share_to_feed": True,
        }
        if cover_url:
            ig_args["cover_url"] = cover_url
        ig_c = exec_tool(
            api_key,
            "INSTAGRAM_POST_IG_USER_MEDIA",
            IG_ACCOUNT,
            ig_args,
            "Create Instagram Reel media container.",
        )
        cid = (ig_c.get("data") or {}).get("id")
        if cid:
            ig_p = exec_tool(
                api_key,
                "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH",
                IG_ACCOUNT,
                {
                    "ig_user_id": IG_USER_ID,
                    "creation_id": str(cid),
                    "max_wait_seconds": 120,
                    "poll_interval_seconds": 5,
                },
                "Publish Instagram Reel media container.",
            )
            if ig_p.get("successful") is False:
                results["instagram_error"] = ig_p
            else:
                results["instagram"] = ig_p
        else:
            results["instagram_error"] = ig_c
    except Exception as exc:
        results["instagram_error"] = str(exc)

    # 3. YouTube Shorts (download inside Composio workbench, upload to S3, then upload to YT)
    try:
        yt_title = (item["title"][:88] + " #Shorts") if "#Shorts" not in item["title"] else item["title"][:100]
        wb_code = f"""
import json, requests
r = requests.get({json.dumps(video_url)}, timeout=120)
r.raise_for_status()
local_path = "/tmp/{item['slug']}.mp4"
with open(local_path, "wb") as f:
    f.write(r.content)
up_res, up_err = upload_local_file(local_path)
if up_err or not up_res:
    print(json.dumps({{"res": {{}}, "err": f"upload_local_file failed: {{up_err}} {{up_res}}"}}))
else:
    s3key = up_res.get("s3key") or (up_res.get("data") or {{}}).get("s3key") or up_res.get("key")
    file_obj = {{"name": "{item['slug']}.mp4", "mimetype": "video/mp4", "s3key": s3key}} if s3key else up_res
    yt_res, yt_err = run_composio_tool(
        "YOUTUBE_UPLOAD_VIDEO",
        {{
            "title": {json.dumps(yt_title)},
            "description": {json.dumps(item["caption"])},
            "tags": ["SafeDeen", "MuslimParenting", "Quran", "Shorts"],
            "categoryId": "27",
            "privacyStatus": "public",
            "videoFilePath": file_obj,
        }},
        account={json.dumps(YT_ACCOUNT)},
    )
    print(json.dumps({{"res": yt_res, "err": yt_err}}))
"""
        wb_out = call_composio_mcp(
            api_key,
            "COMPOSIO_REMOTE_WORKBENCH",
            {
                "session_id": "safedeen_daily",
                "thought": "Download Reel MP4, upload to Composio S3, and upload to YouTube Shorts.",
                "code_to_execute": wb_code,
            },
            timeout=180,
        )
        stdout = (wb_out.get("data") or {}).get("stdout", "")
        last_line = stdout.strip().splitlines()[-1] if stdout.strip() else "{}"
        parsed_yt = json.loads(last_line) if last_line.startswith("{") else {"raw": stdout}
        if parsed_yt.get("err") or not parsed_yt.get("res"):
            results["youtube_error"] = parsed_yt
        else:
            results["youtube"] = parsed_yt["res"]
    except Exception as exc:
        results["youtube_error"] = str(exc)

    # 4. Pinterest Pin
    if cover_url:
        try:
            pin = exec_tool(
                api_key,
                "PINTEREST_CREATE_PIN",
                PIN_ACCOUNT,
                {
                    "board_id": PIN_BOARD_ID,
                    "title": item["title"][:100],
                    "description": item["caption"][:740],
                    "link": "https://safedeen.com",
                    "media_source": {"source_type": "image_url", "url": cover_url},
                },
                "Create Pinterest Pin for scheduled SafeDeen Reel.",
            )
            if pin.get("successful") is False:
                results["pinterest_error"] = pin
            else:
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

    api_key = os.environ["COMPOSIO_API_KEY"].strip()
    all_failed = True
    for item in due[:MAX_PER_RUN]:
        if publish_item(api_key, item, raw_base, today):
            all_failed = False
        changed = True

    if changed:
        save_queue(queue)

    if all_failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
