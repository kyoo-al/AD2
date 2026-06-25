# Классификатор отзывов — LLM Pipeline

Скрипт читает отзывы с русскоязычных площадок (2ГИС — карты, Otzovik — товары),
отправляет каждый отзыв в NVIDIA Nemotron 3 Ultra через OpenRouter и сохраняет
структурированный JSON с тональностью и темами.

## Задача

Задание 2 — API-пайплайн: данные → LLM → результат.
Вариант: классификация отзывов. Скрипт читает отзывы → LLM определяет
тональность (`positive` / `negative` / `neutral`) и темы → результат в JSON.

## Пайплайн

```
Источник 1: 2ГИС reviews API (карты)
Источник 2: Otzovik (отзывы о товарах)
        |
        v
input_reviews.json   (собранные отзывы — входные данные)
        |
        v
OpenRouter  openrouter.ai/api/v1/chat/completions
  model: nvidia/nemotron-3-ultra-550b-a55b:free
        |
        v
results.json   (тональность + темы по каждому отзыву)
```

## Структура проекта

```
lab2al/
├── pipeline.py          # основной скрипт
├── reviews.csv          # пример входных данных для режима --csv
├── input_reviews.json   # собранные отзывы (входные данные)
├── results.json         # результат классификации
├── requirements.txt     # зависимости (только stdlib)
└── README.md
```

## Установка и запуск

### 1. Python 3.8+ — без зависимостей

```bash
python --version   # 3.8 и выше
```

### 2. Ключ OpenRouter

Создать файл `.env` в папке:

```
OPENROUTER_API_KEY=sk-or-v1-...
```

Ключ берётся на https://openrouter.ai → Keys → Create Key.
Модель `nvidia/nemotron-3-super-120b-a12b:free`.

### 3. Запуск

```bash
python pipeline.py
```

Скрипт соберёт отзывы с 2ГИС и Otzovik, сохранит их в `input_reviews.json`,
классифицирует каждый и запишет `results.json`.

### 4. Запуск из CSV

```bash
python pipeline.py --csv reviews.csv
```

Колонки CSV: `id,source,object,category,author,rating,date,text`.

## Источники

| Источник | Тип | Endpoint |
|----------|-----|----------|
| 2ГИС | карты / заведения | `public-api.reviews.2gis.com/2.0/branches/{id}/reviews` |
| Otzovik | отзывы о товарах | `otzovik.com/reviews/{product}/` |

Wildberries, DNS и Ozon из окружения запуска недоступны (обрыв TLS / анти-бот 401/307),
поэтому взяты две читаемые площадки: 2ГИС (карты) и Otzovik (товары).

## Пример входных данных (`input_reviews.json`)

```json
{
  "source": "2gis",
  "object": "Кофейня (2ГИС, Москва)",
  "author_rating": 5,
  "text": "Вкусный кофе, приятная атмосфера, вкусная еда"
}
```

## Пример выходных данных (`results.json`)

```json
{
  "meta": {
    "task": "Классификация отзывов: тональность (positive/negative/neutral) + темы",
    "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
    "total_reviews": 12,
    "classified_ok": 12,
    "sentiment_distribution": {"positive": 9, "negative": 1, "neutral": 2},
    "by_source": {"2gis": 6, "otzovik": 6},
    "top_topics": [["кофе", 4], ["атмосфера", 3], ["цена", 2]]
  },
  "reviews": [
    {
      "source": "2gis",
      "object": "Кофейня (2ГИС, Москва)",
      "author_rating": 5,
      "text": "Вкусный кофе, приятная атмосфера, вкусная еда",
      "classification": {
        "sentiment": "positive",
        "confidence": "high",
        "topics": ["кофе", "атмосфера", "еда"],
        "aspects": [
          {"aspect": "кофе", "sentiment": "positive"},
          {"aspect": "атмосфера", "sentiment": "positive"}
        ],
        "summary": "Гостю понравились кофе, атмосфера и еда."
      },
      "status": "ok"
    }
  ]
}
```

## Поля ответа модели

| Поле | Тип | Описание |
|------|-----|----------|
| `sentiment` | positive/negative/neutral | Тональность отзыва |
| `confidence` | high/medium/low | Уверенность модели |
| `topics` | string[] | Темы отзыва (доставка, цена, вкус, батарея…) |
| `aspects` | object[] | Аспекты с отдельной тональностью |
| `summary` | string | Суть отзыва одним предложением |

## Модель

**NVIDIA Nemotron 3 Super 120B** (`nvidia/nemotron-3-super-120b-a12b:free`) — мощная модель с хорошей поддержкой структурированных JSON-ответов. Доступна бесплатно через OpenRouter:
https://openrouter.ai/nvidia/nemotron-3-super-120b-a12b

