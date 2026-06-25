import csv
import html
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent


def _load_env(path):
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            value = value.strip().strip('"').strip("'")
            if key.strip() and key.strip() not in os.environ:
                os.environ[key.strip()] = value
    except FileNotFoundError:
        pass


_load_env(BASE_DIR / ".env")


OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
MODEL              = "nvidia/nemotron-3-super-120b-a12b:free"
BASE_URL           = "https://openrouter.ai/api/v1/chat/completions"
INPUT_FILE         = str(BASE_DIR / "input_reviews.json")
OUTPUT_FILE        = str(BASE_DIR / "results.json")
REVIEWS_PER_SOURCE = 6


GIS_REVIEWS_KEY = "6e7e1929-4ea9-4a5d-8c05-d601860389bd"
GIS_FIRMS = [
    ("3518966490275528", "Мариинский театр, приморская сцена (2ГИС, Владивосток)"),
    ("70000001029715652", "Калина Молл, торгово-выставочный комплекс (2ГИС, Владивосток)"),
    ("70000001034326265", "Sushibar Family, ресторан японской кухни (2ГИС, Владивосток)"),
    ("70000001100306183", "Oh, my coffee!, кофейня на набережной (2ГИС, Владивосток)"),
]

OTZOVIK_PRODUCTS = [
    ("https://otzovik.com/reviews/smartphone_apple_iphone_15/",   "Смартфон Apple iPhone 15"),
    ("https://otzovik.com/reviews/smartphone_samsung_galaxy_a55/", "Смартфон Samsung Galaxy A55"),
]

WEB_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"),
    "Accept-Language": "ru-RU,ru;q=0.9",
}


def clean_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def to_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def http_get(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers=WEB_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_2gis(limit: int) -> list:
    reviews = []
    for firm_id, label in GIS_FIRMS:
        if len(reviews) >= limit:
            break
        url = (f"https://public-api.reviews.2gis.com/2.0/branches/{firm_id}/reviews"
               f"?limit=3&rated=true&fields=meta.branch_rating,meta.branch_reviews_count"
               f"&key={GIS_REVIEWS_KEY}&locale=ru_RU&sort_by=date_created")
        try:
            data = json.loads(http_get(url).decode("utf-8"))
        except Exception as e:
            print(f"  2ГИС firm {firm_id} недоступен: {e}")
            continue

        for r in data.get("reviews", []):
            text = clean_text(r.get("text", ""))
            if len(text) < 15:
                continue
            user = r.get("user") or {}
            reviews.append({
                "id":            f"2gis_{r.get('id')}",
                "source":        "2gis",
                "object":        label,
                "category":      "кафе/кофейня",
                "author":        clean_text(user.get("first_name", "")) or "аноним",
                "author_rating": to_int(r.get("rating")),
                "date":          (r.get("date_created") or "")[:10],
                "url":           r.get("url", ""),
                "text":          text,
            })
            if len(reviews) >= limit:
                break
    return reviews


def fetch_otzovik(limit: int) -> list:
    reviews = []
    per_product = max(1, limit // max(1, len(OTZOVIK_PRODUCTS)))
    for url, name in OTZOVIK_PRODUCTS:
        if len(reviews) >= limit:
            break
        try:
            doc = http_get(url, timeout=20).decode("utf-8", errors="ignore")
        except Exception as e:
            print(f"  Otzovik {name} недоступен: {e}")
            continue

        taken = 0
        for block in re.split(r'itemprop="review"', doc)[1:]:
            if taken >= per_product or len(reviews) >= limit:
                break
            title  = re.search(r'class="review-title"[^>]*>([^<]+)', block)
            teaser = re.search(r'class="review-teaser"[^>]*>(.*?)</div>', block, re.S)
            rating = re.search(r'itemprop="ratingValue"\s+content="(\d+)"', block)
            rid    = re.search(r'/review_(\d+)\.html', block)
            if not (title and teaser):
                continue
            headline = clean_text(title.group(1))
            body     = clean_text(teaser.group(1)).rstrip(". ")
            full     = f"{headline}. {body}" if headline else body
            if len(full) < 20:
                continue
            reviews.append({
                "id":            f"otzovik_{rid.group(1) if rid else taken}",
                "source":        "otzovik",
                "object":        name,
                "category":      "электроника/смартфон",
                "author":        "пользователь Otzovik",
                "author_rating": to_int(rating.group(1)) if rating else None,
                "date":          "",
                "url":           url,
                "text":          full,
            })
            taken += 1
    return reviews


def fetch_csv(path: str) -> list:
    reviews = []
    with open(path, encoding="utf-8") as f:
        for i, row in enumerate(csv.DictReader(f), 1):
            text = clean_text(row.get("text", ""))
            if not text:
                continue
            reviews.append({
                "id":            row.get("id") or f"csv_{i}",
                "source":        row.get("source", "csv"),
                "object":        row.get("object", ""),
                "category":      row.get("category", ""),
                "author":        row.get("author", ""),
                "author_rating": to_int(row.get("rating")),
                "date":          row.get("date", ""),
                "url":           row.get("url", ""),
                "text":          text,
            })
    return reviews


SYSTEM_PROMPT = """Ты — система анализа клиентских отзывов на русском языке.
Тебе дают один отзыв. Определи тональность и темы.
Верни ТОЛЬКО валидный JSON без markdown и пояснений:
{
  "sentiment": "positive|negative|neutral",
  "confidence": "high|medium|low",
  "topics": ["краткие темы отзыва, 1-4 шт., нижний регистр"],
  "aspects": [{"aspect": "что упомянуто", "sentiment": "positive|negative|neutral"}],
  "summary": "одно короткое предложение — суть отзыва"
}
sentiment — по общему тону. topics — например: доставка, цена, качество,
сервис, вкус, атмосфера, экран, батарея, камера."""


def classify(review: dict) -> dict:
    payload = json.dumps({
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content":
                f"Площадка: {review['source']}\n"
                f"Объект: {review['object']}\n"
                f"Текст отзыва:\n{review['text']}"},
        ],
        "temperature": 0.1,
        "max_tokens": 600,
        "response_format": {"type": "json_object"},
    }).encode("utf-8")

    headers = {
        "Content-Type":  "application/json",
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "HTTP-Referer":  "https://github.com/review-classifier/review-classifier",
        "X-Title":       "Review Classifier",
    }

    for attempt in range(1, 6):
        try:
            req = urllib.request.Request(BASE_URL, data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=90) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            if not raw.get("choices"):
                if attempt < 5:
                    print(f"    ответ без choices (лимит?), ждём 15с (попытка {attempt})...")
                    time.sleep(15)
                    continue
                raise RuntimeError(f"ответ без choices: {str(raw.get('error'))[:200]}")
            content = raw["choices"][0]["message"]["content"].strip()
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            m = re.search(r"\{.*\}", content, re.S)
            return json.loads(m.group(0) if m else content)
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", errors="ignore")
            if e.code in (429, 503) and attempt < 5:
                print(f"    rate limit, ждём 15с (попытка {attempt})...")
                time.sleep(15)
            else:
                raise RuntimeError(f"HTTP {e.code}: {err[:200]}")
        except json.JSONDecodeError:
            if attempt < 5:
                print(f"    невалидный JSON, повтор (попытка {attempt})...")
                time.sleep(3)
            else:
                raise RuntimeError("LLM вернул невалидный JSON после 5 попыток")
    raise RuntimeError("Превышено число попыток")


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    if not OPENROUTER_API_KEY:
        print("ERROR: OPENROUTER_API_KEY не найден. Добавьте в .env: OPENROUTER_API_KEY=sk-or-v1-...")
        sys.exit(1)
    print(f"Ключ загружен: {OPENROUTER_API_KEY[:12]}...")
    print(f"Модель       : {MODEL}\n")

    if "--csv" in sys.argv:
        path = sys.argv[sys.argv.index("--csv") + 1]
        print(f"Источник: CSV {path}")
        reviews = fetch_csv(path)
    else:
        print("Источник 1: 2ГИС (карты)")
        gis = fetch_2gis(REVIEWS_PER_SOURCE)
        print(f"  собрано: {len(gis)}")
        print("Источник 2: Otzovik (товары)")
        otz = fetch_otzovik(REVIEWS_PER_SOURCE)
        print(f"  собрано: {len(otz)}")
        reviews = gis + otz

    if not reviews:
        print("Не удалось получить ни одного отзыва.")
        sys.exit(1)

    with open(INPUT_FILE, "w", encoding="utf-8") as f:
        json.dump({"fetched_at": now(), "count": len(reviews), "reviews": reviews},
                  f, ensure_ascii=False, indent=2)
    print(f"\nВсего отзывов: {len(reviews)} -> {INPUT_FILE}\n")

    out, errors = [], 0
    for i, rv in enumerate(reviews, 1):
        print(f"[{i}/{len(reviews)}] {rv['source']:8s} | {rv['text'][:55]}...")
        item = dict(rv)
        try:
            cls = classify(rv)
            item["classification"] = cls
            item["status"] = "ok"
            print(f"      -> {cls.get('sentiment','?'):8s} | темы: {', '.join(cls.get('topics', []))}")
        except Exception as e:
            errors += 1
            item["classification"] = {}
            item["status"] = f"error: {e}"
            print(f"      -> ошибка: {e}")
        out.append(item)
        save_results(out, errors)          
        if i < len(reviews):
            time.sleep(3)

    ok = sum(1 for r in out if r["status"] == "ok")
    print(f"\nГотово. {OUTPUT_FILE} | ok: {ok}/{len(out)} | ошибок: {errors}")


def save_results(out: list, errors: int):
    ok = [r for r in out if r["status"] == "ok"]
    sent = {"positive": 0, "negative": 0, "neutral": 0}
    by_source, topics = {}, {}
    for r in ok:
        s = r["classification"].get("sentiment")
        if s in sent:
            sent[s] += 1
        by_source[r["source"]] = by_source.get(r["source"], 0) + 1
        for t in r["classification"].get("topics", []):
            topics[t] = topics.get(t, 0) + 1

    output = {
        "meta": {
            "task":         "Классификация отзывов: тональность (positive/negative/neutral) + темы",
            "model":        MODEL,
            "sources":      ["2ГИС reviews API", "Otzovik"],
            "generated_at": now(),
            "total_reviews": len(out),
            "classified_ok": len(ok),
            "errors":        errors,
            "sentiment_distribution": sent,
            "by_source":     by_source,
            "top_topics":    sorted(topics.items(), key=lambda x: -x[1])[:10],
        },
        "reviews": out,
    }
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
