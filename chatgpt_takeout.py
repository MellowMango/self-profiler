#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Dump full ChatGPT history by pasting DevTools "Copy as cURL".
- Handles lowercase/uppercase headers
- Accepts -H 'Header: value' and -b 'cookie string'
- Paginates /backend-api/conversations and fetches each /backend-api/conversation/{id}
"""

import argparse, json, os, re, sys, time, zipfile, pathlib, datetime, urllib.parse
from typing import Dict, Any, List, Tuple, Optional
import requests

# -------- utils --------
def now_iso():
    return datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"

def read_text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")

# -------- cURL parsing (robust, case-insensitive) --------
HDR_RE = re.compile(r"""-H\s+(?P<q>["'])(?P<hdr>.+?)\1""", re.DOTALL)
URL_RE = re.compile(r"""curl\s+(?P<q>['"])(?P<url>https?://[^'"]+)\1""", re.IGNORECASE)
B_COOKIE_RE = re.compile(r"""-b\s+(?P<q>['"])(?P<cookie>.+?)\1""", re.DOTALL)

def parse_curl(curl_text: str) -> Tuple[str, Dict[str, str]]:
    """
    Returns (base_url, headers_dict) where headers keys are canonicalized (Title-Case)
    and include Cookie if present in either -H 'cookie: ...' or -b '...'.
    """
    # squash line continuations
    text = curl_text.replace("\\\n", " ").replace("\\\r\n", " ")
    # URL
    murl = URL_RE.search(text)
    if not murl:
        raise ValueError("Could not find URL in cURL (starts with: curl 'https://...').")
    url = murl.group("url").strip()
    # gather headers
    headers_raw: Dict[str, str] = {}
    for m in HDR_RE.finditer(text):
        pair = m.group("hdr")
        if ":" not in pair:
            continue
        k, v = pair.split(":", 1)
        k = k.strip()
        v = v.strip()
        headers_raw[k] = v
    # cookie from -b as well
    mb = B_COOKIE_RE.search(text)
    if mb:
        headers_raw.setdefault("cookie", mb.group("cookie").strip())

    # normalize to canonical keys (case-insensitive)
    norm = {}
    for k, v in headers_raw.items():
        lk = k.lower()
        if lk == "authorization":
            norm["Authorization"] = v
        elif lk == "cookie":
            norm["Cookie"] = v
        elif lk == "user-agent":
            norm["User-Agent"] = v
        elif lk == "origin":
            norm["Origin"] = v
        elif lk == "referer":
            norm["Referer"] = v
        else:
            # keep other headers if they might matter (CF/device hints)
            norm[k] = v
    # sanity
    if "Authorization" not in norm or not norm["Authorization"].strip():
        raise ValueError("Parsed cURL does not contain Authorization header.")
    # prefer Cookie if present; some envs require CF/device cookies
    # (ok if missing; sometimes bearer works alone on chat.openai.com)
    return url, norm

# -------- minimal Markdown generator --------
def md_from_conversation(convo: Dict[str, Any]) -> str:
    cid = convo.get("conversation_id") or convo.get("id") or ""
    title = convo.get("title") or (convo.get("conversation") or {}).get("title") or cid
    created = convo.get("create_time") or (convo.get("conversation") or {}).get("create_time")
    model = (convo.get("conversation") or {}).get("model", "")
    mapping = convo.get("mapping") or {}

    lines = [f"# {title}".strip(), ""]
    meta = []
    if cid: meta.append(f"ID: `{cid}`")
    if created: meta.append(f"Created: `{created}`")
    if model: meta.append(f"Model: `{model}`")
    if meta:
        lines.append("- " + "\n- ".join(meta))
        lines.append("")

    nodes = []
    for node in mapping.values():
        msg = node.get("message")
        if not msg: continue
        role = (msg.get("author") or {}).get("role") or "unknown"
        ts = msg.get("create_time") or msg.get("update_time") or 0
        content = msg.get("content") or {}
        parts = []
        if isinstance(content.get("parts"), list):
            for p in content["parts"]:
                if isinstance(p, str):
                    parts.append(p)
        elif isinstance(content.get("text"), str):
            parts.append(content["text"])
        text = "\n".join(parts).strip()
        if text:
            nodes.append((ts, role, text))
    nodes.sort(key=lambda x: x[0] or 0)
    for _, role, text in nodes:
        prefix = "**You:**" if role == "user" else "**Assistant:**" if role == "assistant" else f"**{role}:**"
        lines += [prefix, "", text, ""]
    return "\n".join(lines).rstrip() + "\n"

# -------- API client --------
BASE_ORDER = ["https://chatgpt.com", "https://chat.openai.com"]

class Client:
    def __init__(self, base_host: str, headers: Dict[str, str], out_dir: pathlib.Path):
        self.base_order = [base_host] + [h for h in BASE_ORDER if h != base_host]
        self.h = dict(headers)  # will send as-is (browser-identical)
        self.out = out_dir
        self.s = requests.Session()
        # DO NOT override UA/Origin/Referer if provided
        # Ensure Accept for JSON
        if "Accept" not in {k.title(): v for k, v in self.h.items()}:
            self.h["Accept"] = "application/json"

    def _url(self, path: str, idx: int) -> str:
        return self.base_order[idx] + path

    def _get(self, path: str, params=None, retries=8, delay=0.35) -> requests.Response:
        last = None
        for attempt in range(1, retries + 1):
            for i in range(len(self.base_order)):
                try:
                    r = self.s.get(self._url(path, i), headers=self.h, params=params, timeout=45)
                    if r.status_code == 200:
                        return r
                    last = (r.status_code, r.text[:300])
                except Exception as e:
                    last = e
                time.sleep(delay * attempt)
        raise RuntimeError(f"GET failed for {path}: {last}")

    def list_all(self, base_query: Dict[str, str], page_size: int = 50, max_pages: int = 1000) -> List[Dict[str, Any]]:
        items, seen, offset = [], set(), 0
        page_num = 1
        while page_num <= max_pages:
            q = dict(base_query)
            q.update({"offset": offset, "limit": page_size})
            print(f"[list] Fetching page {page_num} (offset={offset}, limit={page_size})...")
            r = self._get("/backend-api/conversations", params=q)
            data = r.json()
            
            # Debug: show API response structure on first page
            if page_num == 1:
                print(f"[debug] API response keys: {list(data.keys())}")
                for key, value in data.items():
                    if key not in ["items", "data"] and not isinstance(value, list):
                        print(f"[debug] {key}: {value}")
            
            chunk = data.get("items") or data.get("data") or []
            new = 0
            for it in chunk:
                cid = it.get("id") or it.get("conversation_id") or it.get("conversationId")
                if cid and cid not in seen:
                    seen.add(cid); items.append(it); new += 1
            print(f"[list] Page {page_num}: got={len(chunk)} new={new} total={len(items)}")
            
            # Check for API pagination indicators
            has_more = data.get("has_more", False)
            total_count = data.get("total", None)
            
            if total_count is not None:
                print(f"[list] API reports total: {total_count}")
            if has_more:
                print(f"[list] API indicates more pages available")
            
            # Stop conditions - be more aggressive about continuing
            if len(chunk) == 0:
                print("[list] No more items, stopping pagination")
                break
            elif total_count is not None and len(items) >= total_count:
                print(f"[list] Reached total count ({total_count})")
                break
            elif len(chunk) < page_size:
                # Only stop if we got less than a full page AND API explicitly says no more
                if has_more:
                    print(f"[list] Got {len(chunk)} < {page_size} but API says has_more=True, continuing...")
                else:
                    print(f"[list] Got {len(chunk)} < {page_size}, likely last page")
                    break
            else:
                # Got a full page - definitely continue
                print(f"[list] Got full page ({len(chunk)} items), continuing to next page...")
            
            offset += page_size
            page_num += 1
            time.sleep(0.08)
        
        if page_num > max_pages:
            print(f"[list] Reached maximum page limit ({max_pages}). Total conversations found: {len(items)}")
        else:
            print(f"[list] Pagination complete. Total conversations found: {len(items)}")
        return items

    def conversation(self, cid: str) -> Dict[str, Any]:
        r = self._get(f"/backend-api/conversation/{cid}")
        return r.json()

# -------- main --------
def main():
    ap = argparse.ArgumentParser(description="Dump ChatGPT conversations using a DevTools 'Copy as cURL'.")
    ap.add_argument("--curl-file", help="Path to a file containing the cURL you copied.")
    ap.add_argument("--curl", help="Paste the cURL string directly (quote it).")
    ap.add_argument("--out", default="chatgpt_takeout", help="Output directory")
    ap.add_argument("--zip", action="store_true", help="Zip the export at the end")
    ap.add_argument("--markdown", action="store_true", help="Also save each conversation as Markdown")
    ap.add_argument("--max-conversations", type=int, default=0, help="Maximum conversations to fetch (0 = all)")
    args = ap.parse_args()

    if not (args.curl_file or args.curl):
        print("Provide --curl-file or --curl.", file=sys.stderr)
        sys.exit(2)

    curl_text = read_text(pathlib.Path(args.curl_file)) if args.curl_file else args.curl
    url, headers = parse_curl(curl_text)

    # decide base host preference from the cURL URL
    host = "https://chatgpt.com" if "chatgpt.com" in url else "https://chat.openai.com"

    # extract base query params from the cURL (we'll keep order/is_archived flags)
    parsed = urllib.parse.urlparse(url)
    base_query = dict(urllib.parse.parse_qsl(parsed.query)) if parsed.query else {}
    # make sure we don't get stuck with weird small limits later
    base_query.pop("offset", None)
    base_query.pop("limit", None)

    out_dir = pathlib.Path(args.out).expanduser().resolve()
    (out_dir / "conversations").mkdir(parents=True, exist_ok=True)

    client = Client(host, headers, out_dir)

    print("[step] Listing all conversations…")
    items = client.list_all(base_query, page_size=50)
    (out_dir / "manifest.list.json").write_text(json.dumps(items, ensure_ascii=False, indent=2))

    # Apply conversation limit if specified
    if args.max_conversations > 0:
        original_count = len(items)
        items = items[:args.max_conversations]
        print(f"[limit] Limited to {len(items)} conversations (out of {original_count} total)")

    fetched = 0
    md_fail = 0
    for i, it in enumerate(items, 1):
        cid = it.get("id") or it.get("conversation_id") or it.get("conversationId")
        if not cid:
            continue
        try:
            data = client.conversation(cid)
            (out_dir / "conversations" / f"{cid}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
            if args.markdown:
                try:
                    md = md_from_conversation(data)
                    (out_dir / "conversations" / f"{cid}.md").write_text(md)
                except Exception:
                    md_fail += 1
            fetched += 1
            print(f"[get] {i}/{len(items)} saved {cid}")
            time.sleep(0.05)
        except Exception as e:
            print(f"[warn] {cid}: {e}")

    manifest = {
        "generated_at": now_iso(),
        "source_host": host,
        "total_listed": len(items),
        "total_fetched": fetched,
        "markdown_failed": md_fail,
        "notes": "Headers/cookies taken from your pasted cURL and replayed for every request."
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))

    if args.zip:
        zp = out_dir.with_suffix(".zip")
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in out_dir.rglob("*"):
                if p.is_file():
                    zf.write(p, p.relative_to(out_dir.parent))
        print(f"[done] Zipped: {zp}")
    print(f"[done] Export complete. {fetched}/{len(items)} conversations saved in {out_dir}")

if __name__ == "__main__":
    main()