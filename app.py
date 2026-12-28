import os, re, json, html, subprocess, textwrap, random, time
from pathlib import Path
from datetime import datetime, timezone
import requests, feedparser, edge_tts
import asyncio

ROOT = Path(__file__).parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
GROQ_KEY = os.getenv("GROQ_API_KEY", "").strip()
PEXELS_KEY = os.getenv("PEXELS_API_KEY", "").strip()

def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", s or ""))).strip()

def collect_items():
    found, seen = [], set()
    for url in CFG["region_feeds"]:
        try:
            feed = feedparser.parse(url)
            for e in feed.entries[:15]:
                title = clean(e.get("title", ""))
                summary = clean(e.get("summary", ""))
                link = e.get("link", "")
                key = title.lower()
                if title and key not in seen:
                    seen.add(key)
                    found.append({"title": title, "summary": summary[:450], "url": link})
        except Exception as ex:
            print("RSS warning:", ex)
    if not found:
        raise RuntimeError("No RSS items received. Retry later.")
    return found[:int(CFG.get("max_topics", 12))]

def groq_json(items):
    if not GROQ_KEY:
        raise RuntimeError("Missing GROQ_API_KEY GitHub secret.")
    url = "https://api.groq.com/openai/v1/chat/completions"
    prompt = f"""
You are an editorial producer for a general-audience Urdu/Hindi short-video channel.
Select ONE genuinely interesting topic from these RSS headlines. Prefer useful, surprising,
science, technology, culture, nature, explainers, or broadly relevant developments.
Do not present an unverified headline as confirmed fact. Avoid medical/financial advice,
political persuasion, graphic violence, and sensational casualty details.
Write in simple conversational Urdu/Hindi in Devanagari script with common English terms
where natural. Return ONLY valid JSON with this schema:
{{
 "topic":"short topic",
 "hook":"one short opening sentence",
 "title":"short video title",
 "scenes":[
   {{"narration":"2 short sentences", "visual_query":"2-5 English words"}},
   {{"narration":"2 short sentences", "visual_query":"2-5 English words"}},
   {{"narration":"2 short sentences", "visual_query":"2-5 English words"}},
   {{"narration":"2 short sentences", "visual_query":"2-5 English words"}}
 ],
 "ending":"one short closing line",
 "description":"short platform description",
 "hashtags":["#Shorts","#..."],
 "verification_note":"what should be checked before publishing"
}}
Keep total narration around {CFG['duration_seconds']} seconds. Be accurate and do not add
numbers, dates, quotes or claims absent from the supplied headline/summary. If details are
unclear, make the video an explainer about the general topic rather than asserting breaking news.
RSS candidates:
{json.dumps(items, ensure_ascii=False)}
"""
    body = {
        "model": "openai/gpt-oss-20b",
        "temperature": 0.45,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role":"system","content":"Return valid JSON only. Never invent factual details."},
            {"role":"user","content":prompt}
        ]
    }
    r = requests.post(url, headers={"Authorization":f"Bearer {GROQ_KEY}",
                                    "Content-Type":"application/json"},
                      json=body, timeout=90)
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    return json.loads(content)

PEXELS_CREDITS = []

def get_pexels_clip(query, index):
    if not PEXELS_KEY:
        return None
    try:
        r = requests.get("https://api.pexels.com/v1/videos/search",
            headers={"Authorization":PEXELS_KEY},
            params={"query":query,"per_page":5,"orientation":"portrait"},
            timeout=30)
        r.raise_for_status()
        videos = r.json().get("videos", [])
        if not videos: return None
        random.shuffle(videos)
        for v in videos:
            files = sorted(v.get("video_files", []),
                           key=lambda x: (x.get("width",0) < 480, abs((x.get("width",0)/max(x.get("height",1),1))-9/16)))
            for f in files:
                if f.get("link") and f.get("width",0) >= 360:
                    dest = OUT / f"clip_{index}.mp4"
                    data = requests.get(f["link"], timeout=60)
                    data.raise_for_status()
                    dest.write_bytes(data.content)
                    PEXELS_CREDITS.append("Video by " + v.get("user", {}).get("name", "Pexels contributor") + " — " + v.get("url", "https://www.pexels.com/"))
                    return dest
    except Exception as e:
        print("Pexels fallback:", e)
    return None

async def make_voice(text, path):
    communicate = edge_tts.Communicate(text, CFG.get("voice","hi-IN-MadhurNeural"))
    await communicate.save(str(path))

def esc_draw(s):
    # Escape FFmpeg drawtext special characters
    return s.replace("\\","\\\\").replace(":","\\:").replace("'","\\'").replace("%","\\%").replace(",","\\,")

def make_card(text, idx, total, duration):
    # Stylish generated card, no external footage required.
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
    subprocess.run(["ffmpeg","-y","-f","lavfi","-i",
        "color=c=#07110f:s=1080x1920:r=25","-t",str(duration),
        "-vf",vf,"-an","-c:v","libx264","-pix_fmt","yuv420p",str(out)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return out

def make_footage_scene(clip, idx, duration, caption):
    out = OUT / f"scene_{idx}.mp4"
    font = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
    safe = esc_draw(caption)
    vf = ("scale=1080:1920:force_original_aspect_ratio=increase,"
          "crop=1080:1920,setsar=1,"
          f"drawbox=x=0:y=1350:w=1080:h=570:color=black@0.58:t=fill,"
          f"drawtext=fontfile={font}:text='{safe}':fontcolor=white:fontsize=48:"
          "line_spacing=16:x=70:y=1460")
    subprocess.run(["ffmpeg","-y","-stream_loop","-1","-i",str(clip),"-t",str(duration),
                    "-vf",vf,"-an","-c:v","libx264","-preset","veryfast",
                    "-pix_fmt","yuv420p",str(out)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return out

def srt_time(seconds):
    ms = int(seconds*1000); h=ms//3600000; ms%=3600000
    m=ms//60000; ms%=60000; s=ms//1000; ms%=1000
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def main():
    items = collect_items()
    story = groq_json(items)
    (OUT/"script.json").write_text(json.dumps({"created_utc":datetime.now(timezone.utc).isoformat(),
        "sources":items,"story":story},ensure_ascii=False,indent=2),encoding="utf-8")

    scenes = story.get("scenes",[])[:6]
    if not scenes: raise RuntimeError("AI returned no scenes.")
    narrations = [story.get("hook","")] + [s.get("narration","") for s in scenes] + [story.get("ending","")]
    narrations = [x.strip() for x in narrations if x and x.strip()]
    full_text = " ".join(narrations)
    voice = OUT/"voice.mp3"
    asyncio.run(make_voice(full_text, voice))

    # Split narration approximately across scene cards; title is first scene.
    captions = [story.get("hook", story.get("title",""))] + [s.get("narration","") for s in scenes]
    queries = [s.get("visual_query","technology abstract") for s in scenes]
    # Intro card plus scene clips. Duration per visual segment is estimated from voice length.
    probe = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration",
        "-of","default=noprint_wrappers=1:nokey=1",str(voice)],capture_output=True,text=True,check=True)
    total = max(12.0,float(probe.stdout.strip()))
    seg_dur = total / max(1,len(captions))
    rendered=[]
    for i, cap in enumerate(captions):
        clip = get_pexels_clip(queries[min(max(i-1,0),len(queries)-1)], i) if i>0 and queries else None
        if clip:
            rendered.append(make_footage_scene(clip,i,seg_dur,cap))
        else:
            rendered.append(make_card(cap,i,len(captions),seg_dur))
    concat = OUT/"concat.txt"
    concat.write_text("".join(f"file '{p.as_posix()}'\n" for p in rendered),encoding="utf-8")
    silent = OUT/"silent.mp4"
    subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(concat),
                    "-c","copy","-movflags","+faststart",str(silent)],
                   check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    final = OUT/"video.mp4"
    subprocess.run(["ffmpeg","-y","-i",str(silent),"-i",str(voice),
                    "-map","0:v:0","-map","1:a:0","-shortest",
                    "-c:v","copy","-c:a","aac","-b:a","128k",
                    "-movflags","+faststart",str(final)],
                   check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)

    # Basic SRT, aligned approximately by character length
    words = [x.strip() for x in narrations if x.strip()]
    weights = [max(1,len(x)) for x in words]
    dur = total * sum(weights)
    t=0.0; lines=[]
    for i,(w,weight) in enumerate(zip(words,weights),1):
        d=total*weight/sum(weights)
        lines += [str(i),f"{srt_time(t)} --> {srt_time(min(total,t+d))}",w,""]
        t += d
    (OUT/"captions.srt").write_text("\n".join(lines),encoding="utf-8")
    (OUT/"publishing.txt").write_text(
        f"TITLE: {story.get('title','')}\n\nDESCRIPTION: {story.get('description','')}\n\n"
        f"HASHTAGS: {' '.join(story.get('hashtags',[]))}\n\n"
        f"VERIFY BEFORE PUBLISHING: {story.get('verification_note','Check primary sources.')}\\n\\n"
        f"STOCK FOOTAGE: Pexels — https://www.pexels.com/\\n"
        + ("\\n".join(PEXELS_CREDITS) if PEXELS_CREDITS else "No Pexels clips used.") + "\\n",
        encoding="utf-8")
    print("SUCCESS:", final)

if __name__ == "__main__":
    main()
