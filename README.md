# 🤖 네이버 블로그 댓글 AI 답글 추천 시스템

블로그 댓글을 자동으로 분석하고, **Google Gemini AI**가 추천하는 답글을 웹 UI에서 확인할 수 있는 시스템입니다.
메인 메뉴에서는 오늘 Gemini 사용량도 함께 확인할 수 있습니다.

---

## 🚀 주요 기능

✅ **자동 댓글 크롤링** - 네이버 블로그 댓글 자동 수집 및 계층 구조 분석  
✅ **AI 답글 추천** - Google Gemini를 사용한 스마트 답글 생성  
✅ **계층형 UI** - 댓글과 대댓글을 명확하게 시각화  
✅ **복사 & 재생성** - 추천 답글을 쉽게 복사하거나 다시 생성  
✅ **보안** - 로그인 정보 불필요 (마우스 클릭으로 직접 웹에서 입력 가능)

---

## 📋 설치 및 실행

### 1️⃣ Google Gemini API 키 생성

```
https://aistudio.google.com/app/apikey
```

위 링크에서 무료로 API 키를 생성하고 복사합니다.

### 2️⃣ 필수 패키지 설치

```bash
pip install -r requirements.txt
```

### 3️⃣ .env 파일 설정

`.env.example` 파일을 복사하여 `.env` 파일을 생성합니다.

```bash
cp .env.example .env
```

`.env` 파일을 열어서 API 키를 입력합니다:

```
GEMINI_API_KEY=YOUR_ACTUAL_API_KEY_HERE
GEMINI_MODEL=gemini-2.5-flash
GEMINI_DAILY_LIMIT=20
```

### 4️⃣ 댓글 크롤링

먼저 `crawler.py`로 댓글을 수집합니다.

```bash
python crawler.py "https://blog.naver.com/yourblogid/postno"
```

**결과:**
- `comments.json` - 모든 댓글
- `target_comments.json` - 답글이 필요한 댓글

### 5️⃣ 웹 서버 실행

```bash
python app.py
```

웹 브라우저에서 아래 URL로 접속합니다:

```
http://localhost:5000
```

---

## 💡 사용 흐름

```
1. python crawler.py (URL 입력)
   ↓
2. target_comments.json 생성
   ↓
3. python app.py
   ↓
4. 웹 브라우저에서 http://localhost:5000 접속
   ↓
5. 댓글 불러오기 → AI 답글 추천 확인
   ↓
6. 📋 복사 버튼으로 답글 복사
   ↓
7. 네이버 블로그에 직접 붙여넣기
```

---

## 📊 파일 구조

```
BlogHelper/
├── crawler.py              # 댓글 크롤링 (Selenium)
├── app.py                  # Flask 웹 서버
├── templates/
│   └── index.html         # 웹 UI
├── requirements.txt        # 필수 패키지
├── .env                    # API 키 설정 파일 (직접 생성)
├── .env.example           # 설정 예시
├── README.md              # 이 파일
├── comments.json          # 크롤링된 모든 댓글
├── target_comments.json   # 답글 필요한 댓글
└── gemini_usage.json      # 오늘 Gemini 사용량 기록
```

---

## 🎯 각 스크립트의 역할

### `crawler.py` - 댓글 수집기
- 네이버 블로그 포스트의 모든 댓글을 크롤링
- 댓글과 대댓글의 계층 구조 파악
- 블로그 주인 댓글 자동 감지
- `target_comments.json`에 답글 필요한 댓글만 저장

**사용:**
```bash
python crawler.py "포스트 URL"
```

### `app.py` - 웹 서버
- 댓글 데이터를 웹으로 표시
- Gemini API를 통한 AI 답글/댓글 생성
- 오늘 Gemini 사용량을 메인 메뉴에서 표시
- 사용자가 쉽게 복사/수정할 수 있는 UI 제공

**사용:**
```env
GEMINI_API_KEY=sk_xxxxxxxxxxxxxxxxxxxxx
GEMINI_MODEL=gemini-2.5-flash
GEMINI_DAILY_LIMIT=20
```
GEMINI_API_KEY=sk_xxxxxxxxxxxxxxxxxxxxx
```

---

## 🔧 Gemini API 설정 (처음 하는 경우)

1. **구글 계정으로 로그인**
   - https://aistudio.google.com/

2. **API 키 생성**
   - "Get API Key" → "Create new API key"

3. API 키 복사

4. `.env` 파일에 붙여넣기

---

## 📝 웹 UI 사용법

### 상단
- **📥 댓글 불러오기** - `target_comments.json`에서 댓글 로드
- **🔄 새로고침** - 페이지 새로고침

### 각 댓글 영역

```
💬 [댓글 작성자]          [작성 날짜]
[댓글 내용]

👑 [블로그주인 대댓글] (있으면 표시)

✨ 추천 답글
[AI가 생성한 답글 내용]

📋 복사    🔄 재생성
```

- **📋 복사** - 추천 답글을 클립보드에 복사 (네이버에 직접 붙여넣기 가능)
- **🔄 재생성** - 다른 스타일의 답글 새로 생성

---

## 🎨 커스터마이징

### AI 답글 스타일 변경

`app.py`의 `generate_reply()` 함수 내 prompt를 수정합니다:

```python
prompt = f"""
당신은 네이버 블로그 운영자입니다. 아래 댓글에 대한 친근하고 정중한 답글을 작성해주세요.
[여기서 톤이나 길이를 수정]
"""
```

### 웹 UI 스타일 변경

`templates/index.html`의 CSS 부분을 수정합니다.

---

## ❓ 자주 묻는 질문

**Q. 로컬호스트(localhost)가 아닌 다른 컴퓨터에서 접속할 수 있나요?**  
A. `app.py`에서 `app.run(host='0.0.0.0', port=5000)`으로 수정하면 됩니다.

**Q. Gemini 사용량은 어디서 보나요?**  
A. 메인 메뉴 상단의 사용량 카드에서 오늘 호출 횟수와 남은 추정치를 확인할 수 있습니다.

**Q. 자동으로 댓글을 게시할 수 있나요?**  
A. 보안상 자동 게시는 구현하지 않았습니다. 웹에서 답글을 복사해서 직접 입력해주세요.

---

## 📄 라이선스

MIT License

