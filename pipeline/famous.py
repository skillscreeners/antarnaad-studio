#!/usr/bin/env python3
"""Famous quotes with real sources, from English Wikiquote, so the reels keep big recognisable names.

Reels with a famous name (Marcus Aurelius, Vivekananda, Kabir, Einstein ...) got 5-10x the views of
original lines, and the hand-checked bank ran out. Wikiquote lists sourced quotes separately from
'Disputed' and 'Misattributed' ones; only the sourced section is used. Gemini then only picks the
short, uplifting or thought-provoking ones, breaks them into lines WITHOUT changing the words (checked),
and translates them into Hindi. Each quote becomes an English and a Hindi entry (posted once in total).

Called from refill.py when unused famous quotes run low; runs on GitHub Actions (Wikiquote is reachable there).
"""
import datetime as dt, hashlib, json, re, sys, urllib.parse, urllib.request

AUTHORS = [  # (name on screen, Wikiquote page)
    ("Marcus Aurelius", "Marcus_Aurelius"), ("Seneca", "Seneca_the_Younger"), ("Epictetus", "Epictetus"),
    ("Socrates", "Socrates"), ("Aristotle", "Aristotle"), ("Plato", "Plato"), ("Confucius", "Confucius"),
    ("Lao Tzu", "Laozi"), ("Buddha", "Gautama_Buddha"), ("Chanakya", "Chanakya"), ("Sun Tzu", "Sun_Tzu"),
    ("Friedrich Nietzsche", "Friedrich_Nietzsche"), ("Arthur Schopenhauer", "Arthur_Schopenhauer"),
    ("Albert Einstein", "Albert_Einstein"), ("Isaac Newton", "Isaac_Newton"), ("Charles Darwin", "Charles_Darwin"),
    ("Leonardo da Vinci", "Leonardo_da_Vinci"), ("William Shakespeare", "William_Shakespeare"),
    ("Johann Wolfgang von Goethe", "Johann_Wolfgang_von_Goethe"), ("Leo Tolstoy", "Leo_Tolstoy"),
    ("Fyodor Dostoevsky", "Fyodor_Dostoevsky"), ("Victor Hugo", "Victor_Hugo"), ("Oscar Wilde", "Oscar_Wilde"),
    ("George Bernard Shaw", "George_Bernard_Shaw"), ("Kahlil Gibran", "Kahlil_Gibran"),
    ("Benjamin Franklin", "Benjamin_Franklin"), ("Ralph Waldo Emerson", "Ralph_Waldo_Emerson"),
    ("Henry David Thoreau", "Henry_David_Thoreau"), ("Abraham Lincoln", "Abraham_Lincoln"),
    ("Theodore Roosevelt", "Theodore_Roosevelt"), ("Winston Churchill", "Winston_Churchill"),
    ("Helen Keller", "Helen_Keller"), ("Nelson Mandela", "Nelson_Mandela"), ("Martin Luther King Jr.", "Martin_Luther_King_Jr."),
    ("Bruce Lee", "Bruce_Lee"), ("Thomas Edison", "Thomas_Edison"), ("Vincent van Gogh", "Vincent_van_Gogh"),
    ("Swami Vivekananda", "Swami_Vivekananda"), ("Rabindranath Tagore", "Rabindranath_Tagore"),
    ("Mahatma Gandhi", "Mahatma_Gandhi"), ("Dr. A. P. J. Abdul Kalam", "A._P._J._Abdul_Kalam"),
    ("Bhagat Singh", "Bhagat_Singh"), ("Subhas Chandra Bose", "Subhas_Chandra_Bose"),
    ("Sardar Vallabhbhai Patel", "Vallabhbhai_Patel"), ("Warren Buffett", "Warren_Buffett"), ("Steve Jobs", "Steve_Jobs"),
    ("Maya Angelou", "Maya_Angelou"), ("Marcus Tullius Cicero", "Marcus_Tullius_Cicero"),
]
STOP = re.compile(r"(disputed|misattributed|attributed|about|quotes about|see also|external links|sources|references|notes|"
                  r"quotes from others|criticism|dialogue)", re.I)
BAD = ["kill", "war", "god", "jesus", "christ", "allah", "church", "bible", "negro", "slave", "sex", "woman is", "women are",
       "jew", "muslim", "hindu", "communis", "fascis", "nazi", "hitler", "death", "die", "suicide", "blood", "drunk", "wine"]

def fetch(page):
    url = "https://en.wikiquote.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "parse", "page": page, "prop": "wikitext", "format": "json", "formatversion": 2, "redirects": 1})
    req = urllib.request.Request(url, headers={"User-Agent": "AntarnaadStudio/1.0 (quote reels; github.com/skillscreeners)"})
    return json.load(urllib.request.urlopen(req, timeout=30))["parse"]["wikitext"]

def clean(t):
    t = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", t, flags=re.S)
    t = re.sub(r"\{\{[^{}]*\}\}", "", t)
    t = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[https?://\S+ ([^\]]*)\]", r"\1", t)
    t = re.sub(r"'{2,}", "", t)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def parse(wikitext):
    """Sourced quotes: [(quote, source)] from the page's main sections, stopping at disputed/misattributed/about."""
    out, cur, stopped = [], None, False
    for line in wikitext.splitlines():
        h = re.match(r"^(=+)\s*(.*?)\s*=+\s*$", line)
        if h:
            if len(h.group(1)) == 2:
                stopped = bool(STOP.search(h.group(2)))
            cur = None
            continue
        if stopped:
            continue
        if re.match(r"^\*[^*:]", line):
            q = clean(line[1:])
            cur = [q, ""]
            out.append(cur)
        elif line.startswith("**") and cur is not None and not cur[1]:
            cur[1] = clean(line.lstrip("*"))
    keep = []
    for q, src in out:
        low = q.lower()
        if not (25 <= len(q) <= 150) or any(re.search(r"\b" + re.escape(b), low) for b in BAD):
            continue
        if not re.search(r"[.!?]$", q) or q.count('"') % 2 or "http" in low:
            continue
        if re.search(r"unverified|attribut|disputed|apocryph|paraphrase", src, re.I):
            continue
        if re.search(r"\b(ye|thee|thou|thy|hath|doth|sholders)\b", low):
            continue   # archaic spelling reads oddly on a Short
        keep.append((q, src[:120]))
    return keep

def _norm(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())

def harvest(ask_gemini, seen_norm, n_authors=6, per_author=4, date=None):
    """New entries (English + Hindi variant per quote) from n_authors pages, rotating daily."""
    date = date or dt.date.today()
    start = (date.toordinal() * n_authors) % len(AUTHORS)
    picks = [AUTHORS[(start + i) % len(AUTHORS)] for i in range(n_authors)]
    cands = []
    for name, page in picks:
        try:
            qs = [(q, s) for q, s in parse(fetch(page)) if _norm(q)[:40] not in seen_norm]
        except Exception as e:
            print(f"::warning::wikiquote {page}: {e}"); continue
        print(f"wikiquote {name}: {len(qs)} sourced candidates")
        cands += [(name, q, s) for q, s in qs[:40]]
    if not cands:
        return []
    listing = "\n".join(f"{i}. [{a}] {q}" for i, (a, q, s) in enumerate(cands))
    ask = ("These are sourced quotes from Wikiquote. Pick at most " + str(per_author * n_authors) + " that work as "
           "a short, uplifting, wise or thought-provoking YouTube Short for an Indian family audience (skip anything "
           "religious, political, dark, sarcastic about groups, jokes, formulas, or anything needing context to make sense). For each pick return: idx; "
           "'lines': the quote split into 2-4 lines of at most 32 characters, using EXACTLY the original words in order "
           "(you may drop only a leading/trailing clause to keep a complete sentence; never reword); 'hi_lines': a natural, "
           "faithful Hindi (Devanagari) translation split into 2-4 lines of at most 30 characters; 'author_hi': the "
           "author's name in Devanagari; 'theme': 'work' if about effort, discipline or career, else 'life'; 'mood': one of "
           "calm, gentle, uplifting, rising. Return only JSON: [{\"idx\": 0, \"lines\": [], \"hi_lines\": [], "
           "\"author_hi\": \"\", \"theme\": \"life\", \"mood\": \"calm\"}]\n\n" + listing)
    try:
        items = ask_gemini(ask)
    except Exception as e:
        print(f"::warning::famous formatting failed: {e}"); return []
    out, today = [], date.isoformat()
    for it in items if isinstance(items, list) else []:
        try:
            a, q, src = cands[int(it["idx"])]
            lines = [l.strip() for l in it["lines"] if l.strip()]
            hi = [l.strip() for l in it["hi_lines"] if l.strip()]
            ahi = str(it.get("author_hi") or a).strip()
        except Exception:
            continue
        if not (2 <= len(lines) <= 4 and 2 <= len(hi) <= 4) or any(len(l) > 36 for l in lines + hi):
            continue
        if _norm(" ".join(lines)) not in _norm(q) or len(_norm(" ".join(lines))) < 0.6 * len(_norm(q)):
            continue   # words changed, or too much cut
        if not all(re.search(r"[ऀ-ॿ]", l) for l in hi) or _norm(q)[:40] in seen_norm:
            continue
        seen_norm.add(_norm(q)[:40])
        slug = re.sub(r"[^a-z]", "", a.lower().split()[-1])[:10]
        base = f"wq-{slug}-{hashlib.sha1(q.encode()).hexdigest()[:8]}"
        theme = it.get("theme") if it.get("theme") in ("life", "work") else "life"
        mood = it.get("mood") if it.get("mood") in ("calm", "gentle", "uplifting", "rising") else "calm"
        tag = "#" + re.sub(r"[^A-Za-z]", "", a.split()[-1] if a != "Lao Tzu" else "LaoTzu")
        common = {"theme": theme, "author_en": a, "source": f"{src} (via Wikiquote)" if src else "Wikiquote (sourced)",
                  "mood": mood, "added": today, "famous": True}
        out.append({**common, "id": base + "-en", "lang": "en", "hook": f"{a} said:", "lines": lines,
                    "subtitle": " ".join(hi), "author": a, "topic_tags": [tag, "#Quotes", "#Wisdom"]})
        out.append({**common, "id": base + "-hi", "lang": "hi", "hook": f"{ahi} कहते हैं:", "lines": hi,
                    "subtitle": q, "author": ahi, "topic_tags": [tag, "#Suvichar", "#HindiQuotes"]})
    print(f"famous: {len(out) // 2} new quotes")
    return out

if __name__ == "__main__":   # quick check of the parser: python pipeline/famous.py Seneca_the_Younger
    for q, s in parse(fetch(sys.argv[1] if len(sys.argv) > 1 else "Seneca_the_Younger"))[:15]:
        print("-", q, "|", s)
