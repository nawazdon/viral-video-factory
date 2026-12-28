import os, re, json, html, subprocess, random, asyncio, time
from pathlib import Path
from datetime import datetime, timezone
import requests, feedparser, edge_tts
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import arabic_reshaper
from bidi.algorithm import get_display

ROOT = Path(__file__).parent
OUT = ROOT / "output"
ASSETS = OUT / "assets"
OUT.mkdir(exist_ok=True)
ASSETS.mkdir(exist_ok=True)
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
GROQ_KEY = os.getenv("GROQ_API_KEY", "").strip()
PEXELS_KEY = os.getenv("PEXELS_API_KEY", "").strip()
W, H = 1080, 1920
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "UrduStoryVideoCreator/2.0 (educational video; contact: project owner)"})
IMAGE_CREDITS = []

def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", s or ""))).strip()

def collect_items():
    found, seen = [], set()
    for url in CFG.get("region_feeds", []):
        try:
            feed = feedparser.parse(url)
            for e in feed.entries[:18]:
                title = clean(e.get("title", ""))
                summary = clean(e.get("summary", ""))
                link = e.get("link", "")
                key = title.lower()
                if title and key not in seen:
                    seen.add(key)
                    found.append({"title": title, "summary": summary[:500], "url": link})
        except Exception as ex:
            print("RSS warning:", ex)
    # If feeds are temporarily empty, Groq can still make a clearly-labelled evergreen explainer.
    return found[:int(CFG.get("max_topics", 15))]

def groq_json(items):
    if not GROQ_KEY:
        raise RuntimeError("Missing GROQ_API_KEY GitHub secret.")
    url = "https://api.groq.com/openai/v1/chat/completions"
    prompt = f"""
You are a careful Pakistani Urdu short-video storyteller and fact-checking editor.
Pick one engaging topic. Mix science/space, history, Islamic history, mysteries,
nature and surprising facts. If reliable RSS headlines exist, you may select one;
otherwise create an evergreen educational explainer and avoid claiming it is breaking news.
Write ONLY in natural Pakistani Urdu using Urdu script (اردو رسم الخط).
NEVER use Devanagari/Hindi script. Keep the language simple, vivid and conversational.
Do not invent dates, numbers, quotations or factual specifics. For Islamic history,
avoid disputed details and mention uncertainty when needed. Avoid graphic violence.
Return ONLY valid JSON:
{{
 "topic":"موضوع",
 "hook":"ایک مختصر زبردست ابتدائی جملہ",
 "title":"مختصر ویڈیو عنوان",
 "scenes":[
  {{"narration":"دو مختصر جملے اردو میں", "visual_query":"English image search words"}},
  {{"narration":"دو مختصر جملے اردو میں", "visual_query":"English image search words"}},
  {{"narration":"دو مختصر جملے اردو میں", "visual_query":"English image search words"}},
  {{"narration":"دو مختصر جملے اردو میں", "visual_query":"English image search words"}},
  {{"narration":"دو مختصر جملے اردو میں", "visual_query":"English image search words"}}
 ],
 "ending":"مختصر اختتامی جملہ",
 "description":"اردو میں مختصر تفصیل",
 "hashtags":["#Shorts","#Urdu"],
 "verification_note":"کیا چیز اشاعت سے پہلے چیک کرنی چاہیے"
}}
Total narration around {CFG.get('duration_seconds',45)} seconds.
RSS candidates (may be empty):
{json.dumps(items, ensure_ascii=False)}
"""
    body = {
        "model": CFG.get("groq_model", "openai/gpt-oss-20b"),
        "temperature": 0.45,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role":"system","content":"Return valid JSON only. Use Pakistani Urdu script exclusively. Never use Devanagari. Do not invent facts."},
            {"role":"user","content":prompt}
        ]
    }
    r = SESSION.post(url, headers={"Authorization":f"Bearer {GROQ_KEY}",
                                   "Content-Type":"application/json"},
                     json=body, timeout=120)
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    data = json.loads(content)
    # Guard against accidental Hindi/Devanagari output.
    joined = json.dumps(data, ensure_ascii=False)
    if re.search(r"[\u0900-\u097F]", joined):
        raise RuntimeError("AI returned Devanagari text. Please rerun; Urdu-only output is required.")
    if not data.get("scenes"):
        raise RuntimeError("AI returned no story scenes.")
    return data

def get_pexels_photo(query, index):
    if not PEXELS_KEY:
        return None
    try:
        r = SESSION.get("https://api.pexels.com/v1/search",
            headers={"Authorization":PEXELS_KEY},
            params={"query":query,"per_page":12,"orientation":"portrait"},
            timeout=35)
        r.raise_for_status()
        photos = r.json().get("photos", [])
        if not photos:
            return None
        p = random.choice(photos)
        src = p.get("src", {})
        url = src.get("large2x") or src.get("large") or src.get("portrait")
        if not url:
            return None
        dest = ASSETS / f"scene_{index}.jpg"
        img = SESSION.get(url, timeout=60)
        img.raise_for_status()
        dest.write_bytes(img.content)
        IMAGE_CREDITS.append(f"Pexels photo by {p.get('photographer','Unknown')} — {p.get('url','https://www.pexels.com/')}")
        return dest
    except Exception as ex:
        print("Pexels photo fallback:", ex)
        return None

def get_commons_photo(query, index):
    # Wikimedia Commons search; only accept files carrying a reusable/free license.
    try:
        api = "https://commons.wikimedia.org/w/api.php"
        params = {"action":"query","format":"json","generator":"search",
                  "gsrsearch":f"filetype:bitmap {query}","gsrnamespace":6,"gsrlimit":12,
                  "prop":"imageinfo","iiprop":"url|extmetadata","iiurlwidth":1600}
        r = SESSION.get(api, params=params, timeout=35)
        r.raise_for_status()
        pages = list(r.json().get("query",{}).get("pages",{}).values())
        random.shuffle(pages)
        for page in pages:
            info = (page.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata", {})
            license_name = clean(meta.get("LicenseShortName",{}).get("value",""))
            if not license_name or not any(x in license_name.lower() for x in
                    ["cc0","public domain","cc by","cc-by","cc by-sa","cc-by-sa"]):
                continue
            url = info.get("thumburl") or info.get("url")
            if not url:
                continue
            dest = ASSETS / f"scene_{index}.jpg"
            data = SESSION.get(url, timeout=60)
            data.raise_for_status()
            dest.write_bytes(data.content)
            artist = clean(meta.get("Artist",{}).get("value","Wikimedia Commons contributor"))
            page_url = "https://commons.wikimedia.org/wiki/" + page.get("title","").replace(" ","_")
            IMAGE_CREDITS.append(f"{page.get('title','Image')} — {license_name}; {artist}; {page_url}")
            return dest
    except Exception as ex:
        print("Wikimedia Commons fallback:", ex)
    return None

def make_fallback_art(index, query):
    # Branded abstract artwork ensures every scene still has a visual if image APIs return nothing.
    img = Image.new("RGB", (W,H), (5,17,18))
    pix = img.load()
    seed = sum(ord(c) for c in query) + index*47
    for y in range(H):
        for x in range(W):
            glow = max(0, 1 - (((x-(W*(0.25+(seed%5)*0.12)))**2 +
                       (y-(H*(0.25+(index%4)*0.18)))**2)**0.5)/1000)
            pix[x,y] = (int(5+5*glow), int(18+45*glow), int(20+30*glow))
    d=ImageDraw.Draw(img)
    d.ellipse((160,430,920,1190), outline=(34,135,112), width=8)
    d.ellipse((260,530,820,1090), outline=(20,75,75), width=5)
    d.line((170,810,910,810), fill=(30,100,88), width=3)
    d.line((540,440,540,1180), fill=(30,100,88), width=3)
    path=ASSETS/f"scene_{index}.jpg"; img.save(path, quality=90)
    return path

def get_scene_image(query, index):
    image = get_pexels_photo(query,index) or get_commons_photo(query,index)
    if image:
        return image
    print(f"No licensed image found for scene {index}; using generated branded artwork.")
    return make_fallback_art(index,query)

def shape_urdu(text):
    try:
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text

def font_path():
    candidates = [
      "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
      "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
      "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]
    for p in candidates:
        if Path(p).exists(): return p
    return None

def make_caption_overlay(text, index):
    overlay=Image.new("RGBA",(W,H),(0,0,0,0))
    draw=ImageDraw.Draw(overlay)
    # dark translucent lower-third, with generous mobile-safe margins
    draw.rounded_rectangle((55,1320,1025,1775), radius=42, fill=(0,0,0,190),
                           outline=(54,190,151,220), width=3)
    fp=font_path()
    font=ImageFont.truetype(fp,56) if fp else ImageFont.load_default()
    # Wrap Urdu by approximate character count; render RTL shaped text.
    words=text.split()
    lines=[]; line=""
    for word in words:
        candidate=(line+" "+word).strip()
        if len(candidate)>25 and line:
            lines.append(line); line=word
        else: line=candidate
    if line: lines.append(line)
    lines=lines[:4]
    y=1390 + max(0,(4-len(lines))*38)
    for ln in lines:
        shaped=shape_urdu(ln)
        box=draw.textbbox((0,0),shaped,font=font)
        tw=box[2]-box[0]
        draw.text(((W-tw)//2,y),shaped,font=font,fill=(255,255,255,255),
                  stroke_width=1,stroke_fill=(0,0,0,180))
        y += 86
    out=ASSETS/f"caption_{index}.png"
    overlay.save(out)
    return out

async def make_voice(text, path):
    voices = CFG.get("voice_fallbacks", ["ur-PK-AsadNeural","ur-PK-UzmaNeural"])
    if CFG.get("voice") and CFG["voice"] not in voices:
        voices = [CFG["voice"]] + voices
    last_error=None
    for voice in voices:
        for attempt in range(4):
            try:
                print(f"Generating Urdu voice: {voice}; attempt {attempt+1}/4")
                await edge_tts.Communicate(text, voice, rate=CFG.get("voice_rate","+3%")).save(str(path))
                if path.exists() and path.stat().st_size > 1000:
                    print("Urdu voice generated:", voice)
                    return voice
                raise RuntimeError("Voice file is empty or too small.")
            except Exception as ex:
                last_error=ex
                print("TTS retry:", repr(ex))
                await asyncio.sleep(2 + attempt*3)
    raise RuntimeError(f"All Urdu TTS voices failed. No Hindi voice fallback was used. Last error: {last_error}")

def srt_time(seconds):
    ms=int(seconds*1000); h=ms//3600000; ms%=3600000
    m=ms//60000; ms%=60000; s=ms//1000; ms%=1000
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def render_scene(image_path, caption, index, duration):
    overlay=make_caption_overlay(caption,index)
    out=OUT/f"scene_{index:02}.mp4"
    # Each still gets a subtle Ken Burns zoom; caption is burned in as a correctly shaped Urdu PNG.
    vf=("scale=1200:2134:force_original_aspect_ratio=increase,crop=1200:2134,"
        "zoompan=z='min(zoom+0.0007,1.10)':d=1:s=1080x1920:fps=25,"
        "scale=1080:1920,setsar=1")
    subprocess.run(["ffmpeg","-y","-loop","1","-i",str(image_path),"-i",str(overlay),
        "-t",f"{duration:.3f}","-filter_complex",
        f"[0:v]{vf}[bg];[bg][1:v]overlay=0:0,format=yuv420p[v]",
        "-map","[v]","-an","-c:v","libx264","-preset","veryfast","-crf","22",
        "-r","25",str(out)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    return out

def main():
    if not GROQ_KEY:
        raise RuntimeError("Missing GROQ_API_KEY GitHub secret.")
    items=collect_items()
    story=groq_json(items)
    (OUT/"script.json").write_text(json.dumps({
        "created_utc":datetime.now(timezone.utc).isoformat(),"sources":items,"story":story
    },ensure_ascii=False,indent=2),encoding="utf-8")
    scenes=story["scenes"][:6]
    narration=[story.get("hook","")] + [s.get("narration","") for s in scenes] + [story.get("ending","")]
    narration=[x.strip() for x in narration if x and x.strip()]
    full_text=" ".join(narration)
    voice=OUT/"voice.mp3"
    selected_voice=asyncio.run(make_voice(full_text,voice))
    captions=[story.get("hook",story.get("title",""))]+[s.get("narration","") for s in scenes]+([story.get("ending","")] if story.get("ending") else [])
    queries=[s.get("visual_query","science discovery") for s in scenes]
    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration",
        "-of","default=noprint_wrappers=1:nokey=1",str(voice)],capture_output=True,text=True,check=True)
    total=max(12.0,float(probe.stdout.strip()))
    weights=[max(1,len(x)) for x in captions]
    seg_durs=[total*w/sum(weights) for w in weights]
    rendered=[]
    for i,cap in enumerate(captions):
        query=queries[min(max(i-1,0),len(queries)-1)]
        image=get_scene_image(query,i)
        rendered.append(render_scene(image,cap,i,seg_durs[i]))
    concat=OUT/"concat.txt"
    concat.write_text("".join(f"file '{p.as_posix()}'\n" for p in rendered),encoding="utf-8")
    silent=OUT/"silent.mp4"
    subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(concat),
        "-c","copy","-movflags","+faststart",str(silent)],check=True,
        stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    final=OUT/"video.mp4"
    subprocess.run(["ffmpeg","-y","-i",str(silent),"-i",str(voice),
        "-map","0:v:0","-map","1:a:0","-shortest","-c:v","copy",
        "-c:a","aac","-b:a","160k","-movflags","+faststart",str(final)],
        check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    # Approximate SRT timings, kept as a separate accessible caption file.
    t=0.0; srt=[]
    for i,(cap,dur) in enumerate(zip(captions,seg_durs),1):
        srt += [str(i),f"{srt_time(t)} --> {srt_time(min(total,t+dur))}",cap,""]
        t+=dur
    (OUT/"captions.srt").write_text("\n".join(srt),encoding="utf-8")
    (OUT/"publishing.txt").write_text(
        f"TITLE: {story.get('title','')}\n\nDESCRIPTION: {story.get('description','')}\n\n"
        f"HASHTAGS: {' '.join(story.get('hashtags',[]))}\n\n"
        f"VOICE: {selected_voice}\n\nVERIFY BEFORE PUBLISHING: {story.get('verification_note','Check primary sources.')}\n\n"
        "IMAGE SOURCES / CREDITS:\n" + ("\n".join(IMAGE_CREDITS) if IMAGE_CREDITS else
        "Generated abstract artwork used where no licensed stock image was available.") + "\n",
        encoding="utf-8")
    print("SUCCESS:",final)

if __name__=="__main__":
    main()
