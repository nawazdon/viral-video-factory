import os, re, json, html, math, subprocess, random, asyncio, time
from pathlib import Path
from datetime import datetime, timezone
import requests, feedparser, edge_tts
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps, features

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
PIXABAY_KEY = os.getenv("PIXABAY_API_KEY", "").strip()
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

def groq_call(messages):
    r = SESSION.post("https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {GROQ_KEY}"}, timeout=180,
        json={"model": CFG.get("groq_model", "openai/gpt-oss-120b"), "temperature": 0.3,
              "response_format": {"type": "json_object"}, "messages": messages})
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])

def groq_json(items, brief):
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
 "image_topic":"1-2 English words for the main subject, e.g. moon",
 "scenes":[
  {{"narration":"دو مختصر جملے اردو میں", "visual_query":"2-3 plain English words, a concrete photographable thing, no commas"}},
  {{"narration":"دو مختصر جملے اردو میں", "visual_query":"2-3 plain English words, a concrete photographable thing, no commas"}},
  {{"narration":"دو مختصر جملے اردو میں", "visual_query":"2-3 plain English words, a concrete photographable thing, no commas"}},
  {{"narration":"دو مختصر جملے اردو میں", "visual_query":"2-3 plain English words, a concrete photographable thing, no commas"}},
  {{"narration":"دو مختصر جملے اردو میں", "visual_query":"2-3 plain English words, a concrete photographable thing, no commas"}}
 ],
 "ending":"مختصر اختتامی جملہ",
 "description":"اردو میں مختصر تفصیل",
 "hashtags":["#Shorts","#Urdu"],
 "verification_note":"کیا چیز اشاعت سے پہلے چیک کرنی چاہیے"
}}
Total narration around {CFG.get('duration_seconds',45)} seconds.
{brief}
RSS candidates (may be empty):
{json.dumps(items, ensure_ascii=False)}
"""
    system = {"role":"system","content":"Return valid JSON only. Use Pakistani Urdu script exclusively. Never use Devanagari. Do not invent facts."}
    draft = groq_call([system, {"role":"user","content":prompt}])
    review = ("Act as a strict Urdu editor and fact checker. Remove or correct every claim that is false or doubtful. "
              "Fix unnatural Urdu, grammar and name spellings. The hook's question must be answered clearly in scene 1. "
              "Keep exactly the same JSON keys. Keep visual_query and image_topic in English. Draft:\n"
              + json.dumps(draft, ensure_ascii=False) + "\nRules the draft must follow:" + brief)
    data = groq_call([system, {"role":"user","content":review}])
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

def get_pixabay_photo(query, index):
    if not PIXABAY_KEY:
        return None
    try:
        r = SESSION.get("https://pixabay.com/api/", timeout=35, params={
            "key": PIXABAY_KEY, "q": query[:100], "image_type": "photo",
            "safesearch": "true", "per_page": 12, "orientation": "vertical"})
        r.raise_for_status()
        hits = r.json().get("hits", [])
        if not hits:
            return None
        hit = random.choice(hits[:6])  # first results are the most relevant
        img = SESSION.get(hit["largeImageURL"], timeout=60)
        img.raise_for_status()
        dest = ASSETS / f"scene_{index}.jpg"
        dest.write_bytes(img.content)
        IMAGE_CREDITS.append(f"Pixabay image by {hit.get('user','Unknown')} - {hit.get('pageURL','https://pixabay.com/')}")
        return dest
    except Exception as ex:
        # the error text can contain the URL with the key, so print only its type
        print("Pixabay fallback:", type(ex).__name__)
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

def query_variants(query, topic):
    words = re.sub(r"[^A-Za-z0-9 ]", " ", query or "").split()
    topic_words = re.sub(r"[^A-Za-z0-9 ]", " ", topic or "").split()
    options = [" ".join(words[:4]), " ".join(words[:2]), " ".join(topic_words[:3])]
    return list(dict.fromkeys(q for q in options if q))

def get_scene_image(query, topic, index):
    for q in query_variants(query, topic):
        image = get_pixabay_photo(q, index) or get_pexels_photo(q, index) or get_commons_photo(q, index)
        if image:
            return image
        print(f"No image for '{q}'")
    return None

def prepare_background(path, index):
    """Every picture fills the whole 9:16 screen (centre crop, no borders)."""
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    frame = ImageOps.fit(img, (W, H), Image.LANCZOS)
    out = ASSETS / f"background_{index}.jpg"
    frame.save(out, quality=92)
    return out

def font_path():
    base = "/usr/share/fonts/truetype/"
    for p in [base + "noto/NotoNastaliqUrdu-Regular.ttf",
              base + "noto/NotoNaskhArabic-Regular.ttf"]:
        if Path(p).exists():
            return p
    raise RuntimeError("No Urdu font found. Install fonts-noto-core.")

def make_caption_overlay(text, index):
    if not features.check("raqm"):
        raise RuntimeError("Pillow has no RAQM support (install libfribidi0).")
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    rtl = {"direction": "rtl", "language": "ur"}
    base = int(CFG.get("caption_size", 42))
    for size in (base, base - 4, base - 8):
        font = ImageFont.truetype(font_path(), size)
        lines, line = [], ""
        for word in text.split():
            candidate = (line + " " + word).strip()
            if line and draw.textlength(candidate, font=font, **rtl) > 760:
                lines.append(line); line = word
            else:
                line = candidate
        if line:
            lines.append(line)
        if len(lines) <= 3:
            break
    step = int(size * 2.1)  # Nastaliq needs tall lines
    box_h = step * len(lines) + 36
    top = 1600 - box_h
    draw.rounded_rectangle((120, top, 960, top + box_h), radius=28, fill=(0, 0, 0, 175))
    for i, ln in enumerate(lines):
        draw.text((W // 2, top + 18 + step * i + step // 2), ln, font=font, anchor="mm",
                  fill="white", stroke_width=1, stroke_fill="black", **rtl)
    out = ASSETS / f"caption_{index}.png"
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

def pick_category():
    wanted = os.getenv("VIDEO_CATEGORY", "").strip()
    if wanted and wanted != "auto":
        return wanted
    rotation = list(CFG["categories"])
    return rotation[datetime.now(timezone.utc).toordinal() % len(rotation)]

def category_brief(category):
    """Returns (extra prompt text, Quran reference or empty)."""
    topic = os.getenv("VIDEO_TOPIC", "").strip()
    brief = f"\nCATEGORY: {CFG['categories'][category]}\n"
    reference = ""
    if category == "islamic":
        if not topic:
            item = random.choice(CFG["quran_stories"])
            topic, reference = item["topic"], item["reference"]
        brief += ("Tell only what the Quran itself says about this story. Do not add names, numbers, "
                  "dialogue or details from folklore. Never invent a hadith or a verse. Use respectful "
                  "titles such as علیہ السلام. visual_query must be scenery or objects only, never people.\n")
    if topic:
        brief += f"TOPIC (must use this): {topic}\nReference: {reference}\n"
    return brief, reference

def eleven_voice(text, path):
    key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    voice_id = CFG.get("elevenlabs_voice_id", "")
    if not voice_id:
        r = SESSION.get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": key}, timeout=60)
        r.raise_for_status()
        voice_id = r.json()["voices"][0]["voice_id"]
        CFG["elevenlabs_voice_id"] = voice_id
    r = SESSION.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        headers={"xi-api-key": key}, timeout=180,
        json={"text": text, "model_id": "eleven_v3", "language_code": "ur"})
    r.raise_for_status()
    path.write_bytes(r.content)

def make_all_voices(sentences):
    """One voice for the whole video: if ElevenLabs fails, redo everything with Edge."""
    paths = [ASSETS / f"tts_{i}.mp3" for i in range(len(sentences))]
    if os.getenv("ELEVENLABS_API_KEY", "").strip():
        try:
            for text, path in zip(sentences, paths):
                eleven_voice(text, path)
            return paths, "ElevenLabs " + CFG["elevenlabs_voice_id"]
        except Exception as ex:
            print("ElevenLabs failed, using Edge voice:", ex)
    name = ""
    for text, path in zip(sentences, paths):
        name = asyncio.run(make_voice(text, path))
    return paths, name

def srt_time(seconds):
    ms=int(seconds*1000); h=ms//3600000; ms%=3600000
    m=ms//60000; ms%=60000; s=ms//1000; ms%=1000
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def run(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

def media_seconds(path):
    r = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration",
        "-of","default=noprint_wrappers=1:nokey=1",str(path)], capture_output=True, text=True, check=True)
    return float(r.stdout.strip())

def split_sentences(text):
    return [x.strip() for x in re.split(r"(?<=[۔؟!])\s+", text or "") if x.strip()]

def trim_voice(src, index):
    """Cut the TTS engine's leading/trailing silence, then pad to whole video frames."""
    trimmed = ASSETS / f"trim_{index}.wav"
    cut = "silenceremove=start_periods=1:start_threshold=-45dB"
    run("ffmpeg","-y","-i",str(src),"-af",f"{cut},areverse,{cut},areverse",str(trimmed))
    duration = math.ceil((media_seconds(trimmed) + 0.2) * 25) / 25
    out = ASSETS / f"voice_{index}.wav"
    run("ffmpeg","-y","-i",str(trimmed),"-af","apad","-t",f"{duration:.2f}",
        "-ar","48000","-ac","1",str(out))
    return out, duration

def render_scene(background, caption, index, duration):
    overlay = make_caption_overlay(caption, index)
    out = OUT/f"scene_{index:02}.mp4"
    frames = round(duration * 25)
    zoom = (f"scale=2160:3840,zoompan=z='1+0.10*on/{frames}':x='iw/2-(iw/zoom/2)':"
            f"y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps=25,setsar=1")
    run("ffmpeg","-y","-i",str(background),"-i",str(overlay),
        "-filter_complex",f"[0:v]{zoom}[bg];[bg][1:v]overlay=0:0,format=yuv420p[v]",
        "-map","[v]","-frames:v",str(frames),"-c:v","libx264","-preset","veryfast",
        "-crf","20","-r","25",str(out))
    return out

def main():
    if not GROQ_KEY:
        raise RuntimeError("Missing GROQ_API_KEY GitHub secret.")
    category = pick_category()
    brief, reference = category_brief(category)
    print("Category:", category)
    items = collect_items() if category == "facts" else []
    story = groq_json(items, brief)
    if reference:
        story["ending"] = story.get("ending", "").strip() + f" حوالہ: {reference}۔"
    (OUT/"script.json").write_text(json.dumps({
        "created_utc":datetime.now(timezone.utc).isoformat(),"sources":items,"story":story
    },ensure_ascii=False,indent=2),encoding="utf-8")
    scenes = story["scenes"][:6]
    if category == "islamic":
        safe = ["desert dunes", "mosque architecture", "night sky stars", "ocean waves", "mountains landscape", "quran book"]
        for n, scene in enumerate(scenes):
            scene["visual_query"] = safe[n % len(safe)]
        story["image_topic"] = "mosque architecture"
    topic = story.get("image_topic", "")
    parts = [(story.get("hook",""), scenes[0].get("visual_query",""))]
    parts += [(x.get("narration",""), x.get("visual_query","")) for x in scenes]
    parts += [(story.get("ending",""), topic)]

    backgrounds = []
    for n, (text, query) in enumerate(parts):
        found = get_scene_image(query, topic, n) if split_sentences(text) else None
        backgrounds.append(prepare_background(found, n) if found else None)
    good = [b for b in backgrounds if b]
    if not good:
        raise RuntimeError("No images found. Add PIXABAY_API_KEY in GitHub secrets.")

    items_to_say, last = [], good[0]
    for (text, _), background in zip(parts, backgrounds):
        last = background or last
        items_to_say += [(sentence, last) for sentence in split_sentences(text)]
    audio, selected_voice = make_all_voices([x[0] for x in items_to_say])

    rendered, voices, srt, t = [], [], [], 0.0
    for i, ((sentence, background), raw) in enumerate(zip(items_to_say, audio)):
        wav, duration = trim_voice(raw, i)
        voices.append(wav)
        rendered.append(render_scene(background, sentence, i, duration))
        srt += [str(i+1), f"{srt_time(t)} --> {srt_time(t+duration)}", sentence, ""]
        t += duration

    def concat_file(name, paths):
        f = OUT / name
        f.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in paths), encoding="utf-8")
        return str(f)

    voice = OUT/"voice.wav"
    run("ffmpeg","-y","-f","concat","-safe","0","-i",concat_file("voices.txt", voices),"-c","copy",str(voice))
    final = OUT/"video.mp4"
    run("ffmpeg","-y","-f","concat","-safe","0","-i",concat_file("concat.txt", rendered),
        "-i",str(voice),"-map","0:v:0","-map","1:a:0","-c:v","copy","-af","loudnorm=I=-14:TP=-1.5",
        "-ar","48000","-c:a","aac","-b:a","160k","-movflags","+faststart",str(final))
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
