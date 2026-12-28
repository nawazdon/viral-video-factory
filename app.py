import os
import re
import json
import html
import subprocess
import random
import asyncio
from pathlib import Path
from datetime import datetime, timezone

import requests
import feedparser
import edge_tts

ROOT = Path(__file__).parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)

CFG = json.loads(
    (ROOT / "config.json").read_text(encoding="utf-8")
)

GROQ_KEY = os.getenv("GROQ_API_KEY", "").strip()
PEXELS_KEY = os.getenv("PEXELS_API_KEY", "").strip()

PEXELS_CREDITS = []


def clean(s):
    return re.sub(
        r"\s+", " ",
        html.unescape(re.sub("<[^>]+>", " ", s or ""))
    ).strip()


# --------------------------------
# TRENDING TOPIC RESEARCH
# --------------------------------

def collect_items():
    found = []
    seen = set()

    feeds = list(CFG.get("region_feeds", []))

    feeds.extend([
        "https://news.google.com/rss/search?q=technology+science+trending&hl=en-PK&gl=PK&ceid=PK:en",
        "https://news.google.com/rss/search?q=viral+interesting+world+news&hl=en-IN&gl=IN&ceid=IN:en",
        "https://news.google.com/rss/search?q=latest+artificial+intelligence&hl=en&gl=US&ceid=US:en",
        "https://news.google.com/rss/search?q=latest+science+discoveries&hl=en&gl=US&ceid=US:en"
    ])

    headers = {
        "User-Agent": "Mozilla/5.0 ViralVideoFactory/1.0"
    }

    for url in feeds:
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=20
            )
            response.raise_for_status()

            feed = feedparser.parse(response.content)

            for entry in feed.entries[:20]:
                title = clean(entry.get("title", ""))
                summary = clean(
                    entry.get(
                        "summary",
                        entry.get("description", "")
                    )
                )

                link = entry.get("link", "")
                key = title.casefold()

                if title and key not in seen:
                    seen.add(key)

                    found.append({
                        "title": title,
                        "summary": summary[:600],
                        "url": link
                    })

        except Exception as error:
            print("RSS warning:", error)

    if found:
        print("RSS topics collected:", len(found))

        return found[:int(CFG.get("max_topics", 12))]

    print(
        "WARNING: RSS unavailable. "
        "Using educational backup topics, not live trends."
    )

    return [
        {
            "title": "How artificial intelligence works",
            "summary": "Educational explanation of everyday AI applications.",
            "url": ""
        },
        {
            "title": "Amazing facts about space",
            "summary": "Educational astronomy and universe explainer.",
            "url": ""
        },
        {
            "title": "How plants make their own food",
            "summary": "Science explanation of photosynthesis.",
            "url": ""
        },
        {
            "title": "Amazing facts about the ocean",
            "summary": "Educational marine science explainer.",
            "url": ""
        },
        {
            "title": "Technology inventions changing the future",
            "summary": "Educational technology explainer.",
            "url": ""
        },
        {
            "title": "Why some animals glow in the dark",
            "summary": "Educational biology explainer.",
            "url": ""
        },
        {
            "title": "How the internet works",
            "summary": "Educational explanation of internet technology.",
            "url": ""
        },
        {
            "title": "Amazing facts about nature",
            "summary": "Educational nature and wildlife explainer.",
            "url": ""
        }
    ][:int(CFG.get("max_topics", 12))]


# --------------------------------
# GROQ AI SCRIPT GENERATOR
# --------------------------------

def groq_json(items):

    if not GROQ_KEY:
        raise RuntimeError(
            "Missing GROQ_API_KEY GitHub secret."
        )

    url = "https://api.groq.com/openai/v1/chat/completions"

    prompt = f"""
You are a professional viral short-video producer.

Create one engaging YouTube Shorts and Instagram Reels
video for a general audience.

NICHE:
Mixed viral topics including technology, science,
interesting facts, nature, world discoveries,
history, culture and useful knowledge.

LANGUAGE:
Simple conversational Hindi and Urdu.
Write narration in Devanagari script.

Choose the most interesting topic from the supplied
research candidates.

If the source is an evergreen backup topic,
do not pretend it is breaking news.

Never invent statistics, dates, quotes or facts.

Create:
- Powerful opening hook
- Interesting storytelling
- Four short scenes
- Strong ending
- Video title
- Description
- Relevant hashtags

Avoid misinformation, dangerous instructions,
medical advice and financial advice.

Return ONLY valid JSON:

{{
 "topic":"selected topic",
 "hook":"opening hook",
 "title":"video title",
 "scenes":[
   {{
    "narration":"scene narration",
    "visual_query":"English visual keywords"
   }},
   {{
    "narration":"scene narration",
    "visual_query":"English visual keywords"
   }},
   {{
    "narration":"scene narration",
    "visual_query":"English visual keywords"
   }},
   {{
    "narration":"scene narration",
    "visual_query":"English visual keywords"
   }}
 ],
 "ending":"closing narration",
 "description":"video description",
 "hashtags":["#Shorts","#Viral"],
 "verification_note":"facts to verify before publishing"
}}

Target duration: {CFG.get("duration_seconds", 45)} seconds.

Research candidates:
{json.dumps(items, ensure_ascii=False)}
"""

    body = {
        "model": "openai/gpt-oss-20b",
        "temperature": 0.45,
        "response_format": {
            "type": "json_object"
        },
        "messages": [
            {
                "role": "system",
                "content": "Return valid JSON only."
            },
            {
                "role": "user",
                "content": prompt
            }
        ]
    }

    response = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {GROQ_KEY}",
            "Content-Type": "application/json"
        },
        json=body,
        timeout=90
    )

    response.raise_for_status()

    content = response.json()["choices"][0]["message"]["content"]

    return json.loads(content)


# --------------------------------
# OPTIONAL PEXELS VIDEO FOOTAGE
# --------------------------------

def get_pexels_clip(query, index):

    if not PEXELS_KEY:
        return None

    try:
        response = requests.get(
            "https://api.pexels.com/v1/videos/search",
            headers={
                "Authorization": PEXELS_KEY
            },
            params={
                "query": query,
                "per_page": 5,
                "orientation": "portrait"
            },
            timeout=30
        )

        response.raise_for_status()

        videos = response.json().get("videos", [])

        if not videos:
            return None

        random.shuffle(videos)

        for video in videos:

            files = sorted(
                video.get("video_files", []),
                key=lambda item: (
                    item.get("width", 0) < 480,
                    abs(
                        item.get("width", 0) /
                        max(item.get("height", 1), 1)
                        - 9 / 16
                    )
                )
            )

            for file in files:

                if file.get("link") and file.get("width", 0) >= 360:

                    destination = OUT / f"clip_{index}.mp4"

                    data = requests.get(
                        file["link"],
                        timeout=60
                    )

                    data.raise_for_status()

                    destination.write_bytes(data.content)

                    PEXELS_CREDITS.append(
                        "Video by " +
                        video.get("user", {}).get(
                            "name",
                            "Pexels contributor"
                        ) +
                        " — " +
                        video.get(
                            "url",
                            "https://www.pexels.com/"
                        )
                    )

                    return destination

    except Exception as error:
        print("Pexels fallback:", error)

    return None


# --------------------------------
# AI VOICE GENERATION
# --------------------------------

async def make_voice(text, path):

    voice = CFG.get(
        "voice",
        "hi-IN-MadhurNeural"
    )

    communicate = edge_tts.Communicate(
        text,
        voice
    )

    await communicate.save(str(path))


# --------------------------------
# TEXT AND VIDEO HELPERS
# --------------------------------

def esc_draw(text):

    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
        .replace(",", "\\,")
    )


def make_card(text, idx, duration):

    output = OUT / f"scene_{idx}.mp4"

    safe = esc_draw(text)

    font = (
        "/usr/share/fonts/truetype/noto/"
        "NotoSansDevanagari-Regular.ttf"
    )

    video_filter = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,setsar=1,"
        "drawbox=x=55:y=240:w=970:h=1440:"
        "color=0x101820@0.82:t=fill,"
        f"drawtext=fontfile={font}:"
        "text='VIRAL EXPLAINER':"
        "fontcolor=0x65E6B5:fontsize=42:x=80:y=330,"
        f"drawtext=fontfile={font}:"
        f"text='{safe}':"
        "fontcolor=white:fontsize=54:line_spacing=22:"
        "x=90:y=(h-text_h)/2:box=0"
    )

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f", "lavfi",
            "-i", "color=c=#07110f:s=1080x1920:r=25",
            "-t", str(duration),
            "-vf", video_filter,
            "-an",
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            str(output)
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE
    )

    return output


def make_footage_scene(clip, idx, duration, caption):

    output = OUT / f"scene_{idx}.mp4"

    font = (
        "/usr/share/fonts/truetype/noto/"
        "NotoSansDevanagari-Regular.ttf"
    )

    safe = esc_draw(caption)

    video_filter = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,setsar=1,"
        "drawbox=x=0:y=1350:w=1080:h=570:"
        "color=black@0.58:t=fill,"
        f"drawtext=fontfile={font}:"
        f"text='{safe}':"
        "fontcolor=white:fontsize=48:"
        "line_spacing=16:x=70:y=1460"
    )

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-stream_loop", "-1",
            "-i", str(clip),
            "-t", str(duration),
            "-vf", video_filter,
            "-an",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-pix_fmt", "yuv420p",
            str(output)
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE
    )

    return output


def srt_time(seconds):

    milliseconds = int(seconds * 1000)

    hours = milliseconds // 3600000
    milliseconds %= 3600000

    minutes = milliseconds // 60000
    milliseconds %= 60000

    secs = milliseconds // 1000
    milliseconds %= 1000

    return (
        f"{hours:02}:"
        f"{minutes:02}:"
        f"{secs:02},"
        f"{milliseconds:03}"
    )


# --------------------------------
# MAIN VIDEO GENERATOR
# --------------------------------

def main():

    print("Starting Viral Video Factory...")

    if not GROQ_KEY:
        raise RuntimeError(
            "GROQ_API_KEY is missing."
        )

    items = collect_items()

    print("Sending research to Groq AI...")

    story = groq_json(items)

    source_mode = (
        "live_rss"
        if any(item.get("url") for item in items)
        else "evergreen_backup"
    )

    script_data = {
        "created_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "sources": items,
        "source_mode": source_mode,
        "story": story
    }

    (OUT / "script.json").write_text(
        json.dumps(
            script_data,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    scenes = story.get("scenes", [])[:6]

    if not scenes:
        raise RuntimeError(
            "AI returned no scenes."
        )

    narrations = (
        [story.get("hook", "")]
        + [
            scene.get("narration", "")
            for scene in scenes
        ]
        + [story.get("ending", "")]
    )

    narrations = [
        text.strip()
        for text in narrations
        if text and text.strip()
    ]

    full_text = " ".join(narrations)

    voice = OUT / "voice.mp3"

    print("Generating AI voice...")

    asyncio.run(
        make_voice(full_text, voice)
    )

    captions = (
        [story.get("hook", story.get("title", ""))]
        + [
            scene.get("narration", "")
            for scene in scenes
        ]
    )

    queries = [
        scene.get(
            "visual_query",
            "technology abstract"
        )
        for scene in scenes
    ]

    probe = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(voice)
        ],
        capture_output=True,
        text=True,
        check=True
    )

    total = max(
        12.0,
        float(probe.stdout.strip())
    )

    segment_duration = (
        total / max(1, len(captions))
    )

    rendered = []

    print("Rendering video scenes...")

    for index, caption in enumerate(captions):

        clip = None

        if index > 0 and queries:

            query = queries[
                min(
                    max(index - 1, 0),
                    len(queries) - 1
                )
            ]

            clip = get_pexels_clip(
                query,
                index
            )

        if clip:

            rendered.append(
                make_footage_scene(
                    clip,
                    index,
                    segment_duration,
                    caption
                )
            )

        else:

            rendered.append(
                make_card(
                    caption,
                    index,
                    segment_duration
                )
            )

    concat = OUT / "concat.txt"

    concat.write_text(
        "".join(
            f"file '{path.as_posix()}'\n"
            for path in rendered
        ),
        encoding="utf-8"
    )

    silent = OUT / "silent.mp4"

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat),
            "-c", "copy",
            "-movflags", "+faststart",
            str(silent)
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE
    )

    final = OUT / "video.mp4"

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i", str(silent),
            "-i", str(voice),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-shortest",
            "-c:v", "copy",
            "-c:a", "aac",
            "-b:a", "128k",
            "-movflags", "+faststart",
            str(final)
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE
    )

    # Generate subtitles

    weights = [
        max(1, len(text))
        for text in narrations
    ]

    lines = []
    current_time = 0.0

    for index, (text, weight) in enumerate(
        zip(narrations, weights),
        1
    ):

        duration = (
            total * weight / sum(weights)
        )

        lines.extend([
            str(index),
            (
                f"{srt_time(current_time)} --> "
                f"{srt_time(min(total, current_time + duration))}"
            ),
            text,
            ""
        ])

        current_time += duration

    (OUT / "captions.srt").write_text(
        "\n".join(lines),
        encoding="utf-8"
    )

    # Publishing information

    publishing = (
        f"TITLE: {story.get('title', '')}\n\n"
        f"DESCRIPTION: {story.get('description', '')}\n\n"
        f"HASHTAGS: {' '.join(story.get('hashtags', []))}\n\n"
        f"VERIFY BEFORE PUBLISHING: "
        f"{story.get('verification_note', 'Check primary sources.')}\n\n"
        f"RESEARCH MODE: {source_mode}\n\n"
        "STOCK FOOTAGE: Pexels\n"
        + (
            "\n".join(PEXELS_CREDITS)
            if PEXELS_CREDITS
            else "No Pexels clips used."
        )
        + "\n"
    )

    (OUT / "publishing.txt").write_text(
        publishing,
        encoding="utf-8"
    )

    print("--------------------------------")
    print("VIDEO GENERATION SUCCESSFUL")
    print("Video:", final)
    print("Research mode:", source_mode)
    print("Subtitles:", OUT / "captions.srt")
    print("Publishing:", OUT / "publishing.txt")
    print("--------------------------------")


if __name__ == "__main__":
    main()
