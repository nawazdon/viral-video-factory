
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
        r"\s+",
        " ",
        html.unescape(re.sub("<[^>]+>", " ", s or ""))
    ).strip()


def collect_items():
    found = []
    seen = set()

    feeds = list(CFG.get("region_feeds", []))

    feeds.extend([
        "https://news.google.com/rss/search?q=technology+science+trending&hl=en-PK&gl=PK&ceid=PK:en",
        "https://news.google.com/rss/search?q=interesting+world+news&hl=en-IN&gl=IN&ceid=IN:en",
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

        except Exception as ex:
            print("RSS warning:", ex)

    if found:
        print(f"Collected {len(found)} RSS headlines.")

        return found[:int(CFG.get("max_topics", 12))]

    print("RSS unavailable. Using backup topics.")

    return [
        {
            "title": "How artificial intelligence works",
            "summary": "Educational AI explainer.",
            "url": ""
        },
        {
            "title": "Why the night sky changes",
            "summary": "Astronomy explainer.",
            "url": ""
        },
        {
            "title": "How plants make their food",
            "summary": "Photosynthesis explainer.",
            "url": ""
        },
        {
            "title": "Why oceans matter",
            "summary": "Nature and climate explainer.",
            "url": ""
        },
        {
            "title": "How satellites work",
            "summary": "Technology explainer.",
            "url": ""
        },
        {
            "title": "Animals that glow in darkness",
            "summary": "Biology explainer.",
            "url": ""
        },
        {
            "title": "How the internet works",
            "summary": "Internet technology explainer.",
            "url": ""
        }
    ]


def groq_json(items):

    if not GROQ_KEY:
        raise RuntimeError(
            "Missing GROQ_API_KEY GitHub secret."
        )

    url = "https://api.groq.com/openai/v1/chat/completions"

    prompt = f"""
You are an AI viral short video producer.

Research the supplied RSS topics and select one
interesting topic for a YouTube Shorts and Instagram Reel.

Create a highly engaging Urdu/Hindi video.

Use simple conversational Urdu/Hindi.
Use Devanagari script with common English terms.

Do not invent facts, statistics or dates.

Return valid JSON only with this structure:

{{
 "topic": "topic",
 "hook": "strong opening",
 "title": "short title",
 "scenes": [
  {{"narration":"short narration", "visual_query":"visual keywords"}},
  {{"narration":"short narration", "visual_query":"visual keywords"}},
  {{"narration":"short narration", "visual_query":"visual keywords"}},
  {{"narration":"short narration", "visual_query":"visual keywords"}}
 ],
 "ending": "closing line",
 "description": "video description",
 "hashtags": ["#Shorts", "#Viral"],
 "verification_note": "facts to verify"
}}

Target duration: {CFG.get("duration_seconds", 35)} seconds.

RSS topics:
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

        random.shuffle(videos)

        for video in videos:

            files = sorted(
                video.get("video_files", []),
                key=lambda x: (
                    x.get("width", 0) < 480,
                    abs(
                        x.get("width", 0) /
                        max(x.get("height", 1), 1)
                        - 9 / 16
                    )
                )
            )

            for file in files:

                if file.get("link") and file.get("width", 0) >= 360:

                    dest = OUT / f"clip_{index}.mp4"

                    data = requests.get(
                        file["link"],
                        timeout=60
                    )

                    data.raise_for_status()
                    dest.write_bytes(data.content)

                    PEXELS_CREDITS.append(
                        "Video by " +
                        video.get("user", {}).get(
                            "name", "Pexels contributor"
                        ) +
                        " — " +
                        video.get(
                            "url",
                            "https://www.pexels.com/"
                        )
                    )

                    return dest

    except Exception as error:
        print("Pexels fallback:", error)

    return None


# IMPROVED VOICE GENERATOR

async def make_voice(text, path):

    voices = [
        CFG.get("voice", "hi-IN-MadhurNeural"),
        "hi-IN-SwaraNeural",
        "ur-PK-AsadNeural",
        "ur-PK-UzmaNeural"
    ]

    last_error = None

    for voice in voices:

        for attempt in range(4):

            try:

                print(
                    f"Generating voice: {voice} "
                    f"Attempt: {attempt + 1}"
                )

                communicate = edge_tts.Communicate(
                    text,
                    voice,
                    rate="+5%"
                )

                await communicate.save(str(path))

                if (
                    path.exists()
                    and path.stat().st_size > 1000
                ):
                    print("Voice generated successfully!")
                    return

                raise RuntimeError("Voice file is empty.")

            except Exception as error:

                last_error = error

                print("TTS error:", error)

                await asyncio.sleep(
                    3 * (attempt + 1)
                )

        print("Trying next voice...")

    raise RuntimeError(
        f"All TTS attempts failed: {last_error}"
    )


def esc_draw(s):

    return (
        s.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
        .replace(",", "\\,")
    )


def make_card(text, idx, total, duration):

    out = OUT / f"scene_{idx}.mp4"

    safe = esc_draw(text)

    font = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"

    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,setsar=1,"
        "drawbox=x=55:y=240:w=970:h=1440:color=0x101820@0.82:t=fill,"
        f"drawtext=fontfile={font}:text='VIRAL EXPLAINER':fontcolor=0x65E6B5:fontsize=42:x=80:y=330,"
        f"drawtext=fontfile={font}:text='{safe}':fontcolor=white:fontsize=54:line_spacing=22:"
        "x=90:y=(h-text_h)/2:box=0"
    )

    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi",
            "-i", "color=c=#07110f:s=1080x1920:r=25",
            "-t", str(duration),
            "-vf", vf,
            "-an",
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            str(out)
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE
    )

    return out


def make_footage_scene(clip, idx, duration, caption):

    out = OUT / f"scene_{idx}.mp4"

    font = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"

    safe = esc_draw(caption)

    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,setsar=1,"
        "drawbox=x=0:y=1350:w=1080:h=570:color=black@0.58:t=fill,"
        f"drawtext=fontfile={font}:text='{safe}':fontcolor=white:fontsize=48:"
        "line_spacing=16:x=70:y=1460"
    )

    subprocess.run(
        [
            "ffmpeg", "-y",
            "-stream_loop", "-1",
            "-i", str(clip),
            "-t", str(duration),
            "-vf", vf,
            "-an",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-pix_fmt", "yuv420p",
            str(out)
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE
    )

    return out


def srt_time(seconds):

    ms = int(seconds * 1000)

    h = ms // 3600000
    ms %= 3600000

    m = ms // 60000
    ms %= 60000

    s = ms // 1000
    ms %= 1000

    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def main():

    print("Starting Viral Video Factory...")

    items = collect_items()

    print("Sending research to Groq AI...")

    story = groq_json(items)

    (OUT / "script.json").write_text(
        json.dumps(
            {
                "created_utc": datetime.now(
                    timezone.utc
                ).isoformat(),
                "sources": items,
                "story": story
            },
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    scenes = story.get("scenes", [])[:6]

    if not scenes:
        raise RuntimeError("AI returned no scenes.")

    narrations = (
        [story.get("hook", "")]
        + [s.get("narration", "") for s in scenes]
        + [story.get("ending", "")]
    )

    narrations = [
        x.strip()
        for x in narrations
        if x and x.strip()
    ]

    full_text = " ".join(narrations)

    voice = OUT / "voice.mp3"

    print("Generating AI voice...")

    asyncio.run(make_voice(full_text, voice))

    captions = (
        [story.get("hook", story.get("title", ""))]
        + [s.get("narration", "") for s in scenes]
    )

    queries = [
        s.get("visual_query", "technology abstract")
        for s in scenes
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

    seg_dur = total / max(1, len(captions))

    rendered = []

    print("Creating video scenes...")

    for i, cap in enumerate(captions):

        clip = (
            get_pexels_clip(
                queries[min(max(i - 1, 0), len(queries) - 1)],
                i
            )
            if i > 0 and queries
            else None
        )

        if clip:

            rendered.append(
                make_footage_scene(
                    clip,
                    i,
                    seg_dur,
                    cap
                )
            )

        else:

            rendered.append(
                make_card(
                    cap,
                    i,
                    len(captions),
                    seg_dur
                )
            )

    concat = OUT / "concat.txt"

    concat.write_text(
        "".join(
            f"file '{p.as_posix()}'\n"
            for p in rendered
        ),
        encoding="utf-8"
    )

    silent = OUT / "silent.mp4"

    subprocess.run(
        [
            "ffmpeg", "-y",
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
            "ffmpeg", "-y",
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

    words = narrations

    weights = [
        max(1, len(x))
        for x in words
    ]

    t = 0.0
    lines = []

    for i, (word, weight) in enumerate(
        zip(words, weights),
        1
    ):

        d = total * weight / sum(weights)

        lines.extend([
            str(i),
            f"{srt_time(t)} --> {srt_time(min(total, t + d))}",
            word,
            ""
        ])

        t += d

    (OUT / "captions.srt").write_text(
        "\n".join(lines),
        encoding="utf-8"
    )

    (OUT / "publishing.txt").write_text(
        f"TITLE: {story.get('title', '')}\n\n"
        f"DESCRIPTION: {story.get('description', '')}\n\n"
        f"HASHTAGS: {' '.join(story.get('hashtags', []))}\n\n"
        f"VERIFY BEFORE PUBLISHING: "
        f"{story.get('verification_note', 'Check primary sources.')}\n\n"
        "STOCK FOOTAGE: Pexels\n"
        "https://www.pexels.com/\n\n"
        + (
            "\n".join(PEXELS_CREDITS)
            if PEXELS_CREDITS
            else "No Pexels clips used."
        ),
        encoding="utf-8"
    )

    print("SUCCESS! VIDEO GENERATED:", final)


if __name__ == "__main__":
    main()
