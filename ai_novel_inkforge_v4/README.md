# INKFORGE - 소설 대필 시스템

하이브리드 AI 소설 집필 도구
- **Ollama (로컬)** → 실제 소설 본문 생성 (검열 없음)
- **Claude API (클라우드)** → 세계관/인물/일관성 관리만

---

## 설치 및 실행

### 1. Ollama 설치 및 모델 다운로드
```bash
# https://ollama.com 에서 설치 후:
ollama pull llama3:8b          # 기본 추천 (5GB)
ollama pull mistral:7b         # 한국어 약간 더 나음
ollama pull EEVE-Korean-10.8B  # 한국어 특화 (권장, 더 무거움)
```

### 2. Python 환경 설정
```bash
python -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Claude API 키 설정
```bash
# .env 파일 생성 또는 환경변수 설정
export ANTHROPIC_API_KEY="sk-ant-..."
```

### 4. 서버 실행
```bash
# Ollama 먼저 실행
ollama serve

# 다른 터미널에서 INKFORGE 실행
python main.py
# 브라우저: http://localhost:8000
# API 문서: http://localhost:8000/docs
```

---

## 아키텍처 설계 원칙

### 데이터 흐름
```
작가 지시사항
    │
    ▼
[컨텍스트 로드] ← StoryStore (인물 상태, 세계관 규칙)
    │
    ▼
[Ollama 로컬 LLM] → 소설 본문 생성 (전투/트라우마 등)
    │                  ↑ 이 텍스트는 클라우드에 미전송
    ▼
[로컬 저장] → chapters.json
    │
    ▼ (챕터 완료 시)
[Ollama로 메타 요약] → "카인이 단검을 잃음" 등 사실만 추출
    │
    ▼
[Claude API] → 일관성 검사, 인물 분석, 플롯 구조 분석
                (메타 요약만 수신, 원본 본문 절대 미수신)
```

### 검열 우회 전략
1. 본문 생성은 100% 로컬 Ollama
2. Claude API는 오직 메타데이터만 처리
3. 요약 변환도 로컬 Ollama로 수행

---

## API 엔드포인트

### 소설 생성 (Ollama)
- `POST /api/generate/stream` - 스트리밍 생성 (SSE)
- `POST /api/generate/once` - 단일 생성
- `GET /api/generate/models` - 사용 가능한 모델 목록
- `POST /api/generate/summarize/{chapter_id}` - 챕터 메타 요약

### 인물 관리 (Claude API)
- `GET /api/characters/` - 인물 목록
- `POST /api/characters/` - 인물 생성 + AI 분석
- `PATCH /api/characters/{id}/inventory` - 소지품 변경
- `PATCH /api/characters/{id}/state` - 상태 메모

### 세계관 (Claude API)
- `GET /api/world/` - 항목 목록
- `POST /api/world/` - 항목 추가 + 충돌 분석
- `GET /api/world/search?q=키워드` - 검색

### 일관성 검사 (Claude API)
- `POST /api/consistency/check` - 수동 검사
- `GET /api/consistency/plot-analysis` - 플롯 구조 분석
- `POST /api/consistency/quick-check/{chapter_id}` - 챕터 자동 검사

### 컨텍스트
- `GET /api/context/chapters` - 챕터 목록
- `GET /api/context/chapters/{id}/context` - 생성용 컨텍스트

---

## 한국어 모델 추천

| 모델 | VRAM | 한국어 품질 | 속도 |
|------|------|------------|------|
| llama3:8b | 8GB | 보통 | 빠름 |
| mistral:7b | 8GB | 보통 | 빠름 |
| EEVE-Korean-10.8B | 12GB | 좋음 | 보통 |
| llama3:70b | 40GB+ | 좋음 | 느림 |

RAM이 부족하면 llama3:8b로 시작하는 것을 권장합니다.
