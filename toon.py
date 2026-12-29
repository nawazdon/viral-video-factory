"""Cartoon story shorts: one AI picture per line, title, progress bar, Roman Urdu captions."""
import os, json, base64, time
from datetime import datetime, timezone
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps
import app

W, H, FPS = 1080, 1920, 25
TOP = 400  # the 1080x1080 picture sits here
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
STYLE = ("2D anime storybook illustration, clean line art, warm golden light, detailed "
         "South Asian setting, expressive faces, no text, no letters, no watermark")
# Quran stories: scenery only, chosen here and not by the AI
SCENERY = ["vast desert dunes at sunset", "starry night sky over mountains", "calm sea under dramatic clouds",
           "mouth of a rocky mountain cave with sun rays", "old stone path through an empty valley",
           "date palm oasis at dawn", "heavy rain over an empty landscape", "empty mosque arches with lanterns"]

def ask_groq(messages):
    for attempt in range(4):
        try:
            return app.groq_call(messages)
        except Exception as ex:
            print("Groq retry:", type(ex).__name__)
            if attempt == 3:
                raise
            time.sleep(65)  # free plan has a per-minute limit

def write_story(brief):
    prompt = f"""Write an ORIGINAL emotional Urdu short story for a vertical video, 60 to 90 seconds.
{brief}
Return JSON:
{{"title":"2-4 word Roman Urdu title",
"characters":{{"Name":"fixed English look: age, hair, face, exact clothes and colours"}},
"lines":[{{"urdu":"one short spoken sentence in Urdu script","roman":"the same sentence in Roman Urdu",
"who":["Name"],"shot":"English: what we see, camera angle, place, time of day"}}]}}
Rules: 18 to 24 lines, each at most 10 words. Line 1 must hook the viewer. Build to a twist and a
touching ending. At most 3 characters. Simple natural Pakistani Urdu. Vary close-ups and wide shots.
No real living people, no gore."""
    system = {"role": "system", "content": "Return valid JSON only. You are a skilled Urdu story writer. Never invent religious quotes."}
    draft = ask_groq([system, {"role": "user", "content": prompt}])
    review = ("Edit this draft: fix unnatural Urdu, logic gaps and factual errors, keep the same JSON keys, "
              "and follow these rules: " + brief + "\n" + json.dumps(draft, ensure_ascii=False))
    time.sleep(30)
    story = ask_groq([system, {"role": "user", "content": review}])
    story["lines"] = [x for x in story.get("lines", []) if x.get("urdu") and x.get("roman")][:26]
    if len(story["lines"]) < 8:
        raise RuntimeError("Story too short, run again.")
    return story

def image_prompt(story, line, n, islamic):
    if islamic:
        return f"{SCENERY[n % len(SCENERY)]}, empty landscape, painterly 2D illustration, warm light, no text"
    cast = story.get("characters", {})
    looks = "; ".join(f"{name}: {cast[name]}" for name in line.get("who", []) if name in cast)
    return f"{line.get('shot','')}. {looks}. {STYLE}"[:2000]

def make_image(prompt, path):
    url = (f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CF_ACCOUNT_ID'].strip()}"
           "/ai/run/@cf/black-forest-labs/flux-1-schnell")
    headers = {"Authorization": f"Bearer {os.environ['CF_API_TOKEN'].strip()}"}
    for attempt in range(3):
        r = app.SESSION.post(url, headers=headers, json={"prompt": prompt, "steps": 6}, timeout=180)
        if r.status_code == 200:
            path.write_bytes(base64.b64decode(r.json()["result"]["image"]))
            return True
        print("Image error", r.status_code, r.text[:200])
        if r.status_code in (401, 403):
            raise RuntimeError("Check CF_ACCOUNT_ID and CF_API_TOKEN.")
        time.sleep(5)
    return False

def wrap(draw, text, font, width):
    lines, line = [], ""
    for word in text.split():
        candidate = (line + " " + word).strip()
        if line and draw.textlength(candidate, font=font) > width:
            lines.append(line); line = word
        else:
            line = candidate
    return lines + [line]

def layers(picture, title, caption, progress, n):
    img = ImageOps.fit(Image.open(picture).convert("RGB"), (W, W), Image.LANCZOS)
    back = ImageOps.fit(img, (W, H)).filter(ImageFilter.GaussianBlur(45))
    back = Image.eval(back, lambda v: int(v * 0.25))
    back_path = app.ASSETS / f"toon_back_{n}.jpg"; back.save(back_path, quality=92)
    pic_path = app.ASSETS / f"toon_pic_{n}.jpg"; img.save(pic_path, quality=95)
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(top)
    size = 66
    while size > 34 and d.textlength(title, font=ImageFont.truetype(FONT, size)) > 960:
        size -= 4
    d.text((W // 2, 260), title, font=ImageFont.truetype(FONT, size), fill=(255, 212, 100), anchor="mm")
    d.line((90, 345, 990, 345), fill=(120, 120, 120, 255), width=5)
    x = 90 + int(900 * progress)
    d.line((90, 345, x, 345), fill=(255, 212, 100), width=7)
    d.ellipse((x - 11, 334, x + 11, 356), fill=(255, 212, 100))
    font = ImageFont.truetype(FONT, 46)
    for i, text in enumerate(wrap(d, caption, font, 920)):
        d.text((W // 2, TOP + W + 70 + i * 64), text, font=font, fill="white", anchor="mm",
               stroke_width=2, stroke_fill="black")
    top_path = app.ASSETS / f"toon_text_{n}.png"; top.save(top_path)
    return back_path, pic_path, top_path

def render(back, pic, text, duration, n):
    out = app.OUT / f"toon_{n:02}.mp4"
    frames = round(duration * FPS)
    move = f"1+0.08*on/{frames}" if n % 2 == 0 else f"1.08-0.08*on/{frames}"  # zoom in, then out
    zoom = (f"scale=2160:2160,zoompan=z='{move}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={W}x{W}:fps={FPS}")
    app.run("ffmpeg", "-y", "-i", str(back), "-i", str(pic), "-i", str(text), "-filter_complex",
            f"[1:v]{zoom}[p];[0:v][p]overlay=0:{TOP}[a];[a][2:v]overlay=0:0,format=yuv420p,setsar=1[v]",
            "-map", "[v]", "-frames:v", str(frames), "-r", str(FPS), "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "20", str(out))
    return out

def concat_list(name, paths):
    f = app.OUT / name
    f.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in paths), encoding="utf-8")
    return str(f)

def main():
    category = app.pick_category()
    brief, reference = app.category_brief(category)
    story = write_story(brief)
    lines = story["lines"]
    if reference:
        lines.append({"urdu": f"حوالہ: {reference}۔", "roman": "Hawala: Quran Majeed", "who": [], "shot": ""})

    pictures, last = [], None
    for n, line in enumerate(lines):
        path = app.ASSETS / f"toon_raw_{n}.jpg"
        if make_image(image_prompt(story, line, n, category == "islamic"), path):
            last = path
        if not last:
            raise RuntimeError("First picture failed, run again.")
        pictures.append(last)

    audio, voice_name = app.make_all_voices([x["urdu"] for x in lines])
    timed = [app.trim_voice(raw, n) for n, raw in enumerate(audio)]
    total = sum(d for _, d in timed)

    videos, srt, t = [], [], 0.0
    for n, (line, picture, (_, duration)) in enumerate(zip(lines, pictures, timed)):
        back, pic, text = layers(picture, story.get("title", "Kahani").upper(), line["roman"], (t + duration) / total, n)
        videos.append(render(back, pic, text, duration, n))
        srt += [str(n + 1), f"{app.srt_time(t)} --> {app.srt_time(t + duration)}", line["roman"], ""]
        t += duration

    voice = app.OUT / "voice.wav"
    app.run("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list("voices.txt", [w for w, _ in timed]),
            "-c", "copy", str(voice))
    final = app.OUT / "video.mp4"
    app.run("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list("concat.txt", videos), "-i", str(voice),
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(final))
    (app.OUT / "captions.srt").write_text("\n".join(srt), encoding="utf-8")
    (app.OUT / "story.json").write_text(json.dumps(story, ensure_ascii=False, indent=2), encoding="utf-8")
    (app.OUT / "publishing.txt").write_text(
        f"{story.get('title','')}\n\nAI-generated pictures and voice ({voice_name}).\n#urdukahani #shorts\n", encoding="utf-8")
    print("SUCCESS:", final, f"{total:.0f}s")

if __name__ == "__main__":
    main()
