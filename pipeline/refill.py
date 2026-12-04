#!/usr/bin/env python3
"""Keeps the quote supply topped up so reels never repeat (standard library only).

When a pool (Hindi/English x life/work) has fewer than LOW unused quotes, asks Gemini's text model for
new ORIGINAL short motivational lines in the Antarnaad style, credited to "Antarnaad" (never to a real
person), checks them and appends them to data/generated.json through the GitHub API.
Runs from the 10-minute check job at most every 3 hours.
"""
import datetime as dt, hashlib, json, os, re, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect_stats, feedback, plan

LOW, BATCH, EVERY_H = 20, 15, 3
BLOCK = ["love", "kiss", "sex", "romance", "girlfriend", "boyfriend", "death", "die ", "dead", "kill", "suicide", "blood",
         "war", "hate", "revenge", "betray", "alcohol", "drunk", "party", "religion", "caste", "modi", "gandhi", "congress",
         "bjp", "प्यार", "इश्क", "मोहब्बत", "मौत", "मरना", "खून", "धोखा", "नफ़रत", "नफरत", "बेवफ़ा", "बदला", "शराब", "जाति",
         "महबूब", "आशिक", "दिल टूट"]
SHAYARI_PROMPT = (
    "Create {n} ORIGINAL motivational Hindi-Urdu shayari for a family-friendly Indian YouTube Shorts channel, in the "
    "spirit of classic inspirational sher: hope after hardship, courage, self-respect, never giving up, the value of "
    "time, the journey being worth it, rising after falling, quiet strength. Each item is one sher (two misre) with "
    "rhythm and a rhyme (qafiya/radeef), written in Devanagari with natural Urdu words (use nukta: ज़, ख़, फ़). Split each "
    "misra into two short lines, so 'lines' has exactly 4 lines of at most 26 characters. 'hook' is 'आज की शायरी:' or a "
    "similar short lead-in; 'subtitle' is a simple English meaning. Strictly no romance, love, heartbreak, wine, "
    "betrayal, death, religion or politics. Do NOT reuse or paraphrase any famous poet's lines (Ghalib, Iqbal, Faiz, "
    "Rahat Indori, Gulzar, Bashir Badr, Dushyant Kumar or anyone); every sher must be new. Avoid these existing ones: ")
LOVE_PROMPT = (
    "Create {n} ORIGINAL romantic Hindi-Urdu shayari for a family-friendly Indian YouTube Shorts channel: sweet, "
    "witty, gently flirty and full of longing or admiration, the kind people send to someone they like (her smile, "
    "waiting for a message, first glance, missing someone, a shy hello). Each is one sher (two misre) with rhythm and "
    "rhyme, in Devanagari with natural Urdu words (use nukta). Split each misra into two short lines so 'lines' has "
    "exactly 4 lines of at most 26 characters. 'hook' is a short lead-in like 'दिल की बात:' and 'subtitle' a simple English "
    "meaning. Clean and respectful only: nothing sexual or about bodies beyond eyes, smile or voice, no obsession, "
    "stalking, jealousy, heartbreak drama, wine, death, religion or politics. Never copy or paraphrase any poet "
    "(Ghalib, Mir, Faiz, Gulzar, Rahat Indori, Jaun Elia, Bashir Badr or anyone); every sher must be new. "
    "Avoid these existing ones: ")
ATTITUDE_PROMPT = (
    "Create {n} ORIGINAL 'attitude shayari' in Hindi-Urdu for an Indian YouTube Shorts channel: confident, bold, "
    "self-respecting lines about walking your own path, not needing approval, quiet strength, rising after people "
    "doubted you, keeping your word, owning your style. Punchy and quotable. Each is one sher with rhythm and rhyme, "
    "in Devanagari with natural Urdu words (use nukta), split into exactly 4 lines of at most 26 characters. 'hook' is "
    "a short lead-in like 'अपना अंदाज़:' and 'subtitle' a simple English meaning. No insults, threats, violence, "
    "revenge, arrogance toward any group, romance, religion or politics. Never copy or paraphrase any poet or film "
    "dialogue; every sher must be new. Avoid these existing ones: ")
TOPICS = {"shayari": "motivational shayari", "love": "romantic shayari", "attitude": "attitude shayari",
          "life": "self-belief, patience, hope, calm mind, gratitude, kindness, resilience, learning, simple living, starting again",
          "work": "hard work, discipline, punctuality, focus, honesty at work, skill-building, finishing what you start, quality, teamwork"}

def _norm(s):
    return re.sub(r"[\W_]+", "", s.lower())

def prompt(lang, theme, avoid):
    lang_rule = ("Write in simple, natural Hindi (Devanagari), like popular Indian 'suvichar' posts. "
                 "Give an English translation in 'subtitle'. 'hook' is a short Hindi lead-in such as 'आज की बात:'."
                 if lang == "hi" else
                 "Write in simple English. Give a Hindi (Devanagari) translation in 'subtitle'. "
                 "'hook' is a short English lead-in such as 'Remember this:'.")
    return (f"Create {BATCH} ORIGINAL short motivational lines for a family-friendly Indian YouTube Shorts channel. "
            f"Themes: {TOPICS[theme]}. {lang_rule} Each item: 2 to 4 short lines, each line at most 28 characters, "
            "written to be read aloud in about 6 seconds. Positive and uplifting only: no romance, heartbreak, betrayal, "
            "revenge, death, religion, caste, politics or named people. Do NOT reuse famous quotes or sayings by anyone; "
            "write new lines. Do not repeat or closely paraphrase any of these existing lines: "
            + " | ".join(avoid[-80:]) +
            '. Return only JSON: [{"hook": "...", "lines": ["...", "..."], "subtitle": "..."}]')

CANDIDATES = ["gemini-3-flash-preview", "gemini-flash-latest", "gemini-flash-lite-latest", "gemini-2.5-flash-lite"]

def ask_gemini(text):
    """Try a few text models (busy or retired models answer 503/404/429) with a short retry each."""
    import time
    key = os.environ["GEMINI_API_KEY"]
    body = {"contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 1.0}}
    models = [os.environ["GEMINI_TEXT_MODEL"]] if os.environ.get("GEMINI_TEXT_MODEL") else CANDIDATES
    err = None
    for model in models:
        for attempt in range(2):
            try:
                req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                             data=json.dumps(body).encode(), method="POST",
                                             headers={"x-goog-api-key": key, "Content-Type": "application/json"})
                r = json.load(urllib.request.urlopen(req, timeout=120))
                print(f"refill: {model} answered")
                return json.loads(r["candidates"][0]["content"]["parts"][0]["text"])
            except Exception as e:
                err = f"{model}: {e}"
                print(f"refill: {err}")
                time.sleep(5)
    raise RuntimeError(err)

LOVE_OK = {"love", "romance", "प्यार", "इश्क", "मोहब्बत", "महबूब", "आशिक"}   # allowed in romantic shayari only

def valid(item, lang, seen, theme="life"):
    try:
        lines = [l.strip() for l in item["lines"]]
        hook, sub = item["hook"].strip(), item["subtitle"].strip()
    except Exception:
        return None
    if not (2 <= len(lines) <= 4) or any(not (2 <= len(l) <= 34) for l in lines) or len(hook) > 40 or len(sub) > 120:
        return None
    text = " ".join(lines + [hook, sub]).lower()
    block = [b for b in BLOCK if not (theme == "love" and b in LOVE_OK)]
    if any(b in text for b in block) or '"' in " ".join(lines):
        return None
    deva = all(re.search(r"[ऀ-ॿ]", l) for l in lines)
    if (lang == "hi") != deva or not re.search(r"[ऀ-ॿ]", sub if lang == "en" else hook):
        return None
    key = _norm("".join(lines))
    if key in seen:
        return None
    seen.add(key)
    return lines, hook, sub

def main(force=False, dry=False):
    gen, sha = collect_stats.get_file("data/generated.json")
    gen = gen or []
    meta = next((g for g in gen if isinstance(g, dict) and g.get("_meta")), None)
    now = dt.datetime.now(dt.timezone.utc)
    if meta and not force and (now - dt.datetime.fromisoformat(meta["updated"])).total_seconds() < EVERY_H * 3600:
        print("refill: checked recently"); return
    if not os.environ.get("GEMINI_API_KEY"):
        print("refill: no GEMINI_API_KEY"); return
    quotes = plan._bank() + [g for g in gen if isinstance(g, dict) and not g.get("_meta") and g["id"] not in {q["id"] for q in plan._bank()}]
    used = feedback.used_ids()
    seen = {_norm("".join(q["lines"])) for q in quotes}
    added = 0
    # famous names first: they get far more views than original lines
    import famous
    fam_unused = {l: sum(1 for q in quotes if q["lang"] == l and not q["id"].startswith(("ai-", "antarnaad-"))
                         and feedback.base_id(q["id"]) not in {feedback.base_id(u) for u in used}) for l in ("hi", "en")}
    print(f"refill: unused famous quotes {fam_unused}")
    if force or fam_unused["en"] < 30 or fam_unused["hi"] < 20:
        seen_norm = {famous._norm(" ".join(q["lines"] if q["lang"] == "en" else [q.get("subtitle", "")]))[:40] for q in quotes}
        for q in famous.harvest(ask_gemini, seen_norm, date=now.date()):
            gen.append(q); added += 1
            if q["lang"] == "en":
                print(f"  + famous: {q['author_en']}: {' / '.join(q['lines'])}  [{q['source']}]")
    for lang in ("hi", "en"):
        for theme in (("life", "work", "shayari", "love", "attitude") if lang == "hi" else ("life", "work")):
            pool = [q for q in quotes if (q["lang"], q.get("theme", "life")) == (lang, theme)]
            unused = [q for q in pool if q["id"] not in used]
            if len(unused) >= LOW and not force:
                continue
            try:
                avoid = [" / ".join(q["lines"]) for q in pool]
                special = {"shayari": SHAYARI_PROMPT, "love": LOVE_PROMPT, "attitude": ATTITUDE_PROMPT}.get(theme)
                items = ask_gemini(special.format(n=BATCH) + " | ".join(avoid[-80:]) +
                                   '. Return only JSON: [{"hook": "...", "lines": ["...", "...", "...", "..."], "subtitle": "..."}]'
                                   if special else prompt(lang, theme, avoid))
            except Exception as e:
                print(f"::warning::refill {lang}/{theme} failed: {e}"); continue
            moods = ["raga", "gentle", "calm"] if theme in ("shayari", "love", "attitude") else ["uplifting", "calm", "rising", "gentle"] + (["raga"] if lang == "hi" else [])
            for it in items if isinstance(items, list) else []:
                v = valid(it, lang, seen, theme)
                if not v:
                    continue
                lines, hook, sub = v
                qid = f"ai-{lang}-{theme}-{hashlib.sha1(''.join(lines).encode()).hexdigest()[:8]}"
                gen.append({"id": qid, "lang": lang, "theme": theme, "hook": hook, "lines": lines, "subtitle": sub,
                            "author": "अंतर्नाद" if lang == "hi" else "Antarnaad", "author_en": "Antarnaad",
                            "source": "Antarnaad original", "mood": moods[int(qid[-2:], 16) % len(moods)],
                            "topic_tags": {"shayari": ["#Shayari", "#MotivationalShayari", "#HindiShayari"],
                                           "love": ["#LoveShayari", "#RomanticShayari", "#HindiShayari"],
                                           "attitude": ["#AttitudeShayari", "#Attitude", "#HindiShayari"]}[theme] if theme in ("shayari", "love", "attitude") else
                                          (["#Suvichar", "#HindiQuotes", "#Motivation"] if lang == "hi" else
                                           ["#MotivationalQuotes", "#DailyMotivation", "#Mindset"]) + (["#WorkEthic"] if theme == "work" else []),
                            "added": now.date().isoformat()})
                added += 1
                print(f"  + {lang}/{theme}: {' / '.join(lines)}")
            print(f"refill {lang}/{theme}: had {len(unused)} unused")
    gen = [g for g in gen if not (isinstance(g, dict) and g.get("_meta"))] + [{"_meta": True, "updated": now.isoformat(timespec="seconds")}]
    if dry:
        print(f"refill (dry run): would add {added}"); return
    collect_stats.put_file("data/generated.json", gen, sha, f"refill: +{added} original lines")
    print(f"refill: added {added}")

if __name__ == "__main__":
    main(force="--force" in sys.argv, dry="--dry" in sys.argv)
