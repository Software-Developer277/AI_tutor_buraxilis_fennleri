# Edu Core — Buraxılış imtahanına hazırlıq

Azərbaycan dili, riyaziyyat və ingilis dili fənləri üzrə dərslər, yoxlama quizləri və yekun imtahan.
Qeydiyyat/giriş var; istifadəçi hər zaman qaldığı yerdən davam edə bilir.

## Funksiyalar

- **Qeydiyyat və giriş** — şifrələr hash-lənmiş şəkildə saxlanılır
- **Ardıcıl dərslər** — əvvəlki dərs keçilməyincə növbəti dərs bağlı qalır
- **Yoxlama quizləri** — hər dərsin sonunda (keçid həddi 66%)
- **Yekun imtahan** — fənnin bütün dərsləri keçildikdən sonra açılır (keçid həddi 60%)
- **Qaldığın yerdən davam et** — son baxılan və ya növbəti açıq dərs dashboard-da göstərilir
- **AI müəllim izahı** — səhv cavablar üçün Claude səbəb və qayda izah edir (açar yoxdursa sadə izah göstərilir)

## Qurulum

```bash
cd edu-core
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## İşə salma

```bash
# (istəyə bağlı) AI izahları üçün
export ANTHROPIC_API_KEY="sk-ant-..."
# export ANTHROPIC_MODEL="claude-haiku-5-5"

# Production üçün mütləq dəyişdirin
export EDU_SECRET="uzun-və-təsadüfi-bir-sətir"

python app.py
```

Brauzerdə `http://127.0.0.1:5000` açın.

Verilənlər bazası (`edu.db`) ilk işə salınmada avtomatik yaradılır. Fərqli yer üçün `EDU_DB` dəyişənini təyin edin.

## Məzmunu dəyişmək

Dərslər, quiz sualları və imtahan sualları `content.py` faylındadır. Yeni sual əlavə etmək üçün yalnız həmin faylı redaktə edin. Dərsin `quiz` siyahısındakı hər sualın `answer` sahəsi düzgün variantın indeksidir (0-dan başlayır).

## Strukturu

```
edu-core/
├── app.py            # Quart backend: auth, progress, quiz, exam, AI
├── content.py        # Dərslər, quizlər, imtahan sualları
├── requirements.txt
├── README.md
└── static/
    ├── index.html    # Tək səhifəli tətbiqin qabığı
    ├── app.js        # Frontend məntiqi
    └── style.css
```

## Qeydlər

- Bu, öyrənmə üçün ilkin versiyadır. Real istifadəyə verməzdən əvvəl HTTPS, güclü `EDU_SECRET` və ayrı verilənlər bazası (məsələn PostgreSQL) tövsiyə olunur.
- Məzmun nümunə xarakteri daşıyır; rəsmi buraxılış imtahanının tələblərinə uyğunluğunu müəllimlə yoxlayın.
