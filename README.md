# 금융거래시스템

React·TypeScript 웹과 FastAPI로 구현한 금융거래 개발 프로젝트입니다.
회원가입부터 계좌 개설, 본인 계좌 간 송금, 거래 검색, 소비 분석과 로컬 AI 금융 도우미까지 제공합니다.
실제 은행과 연결하지 않으며 개발용 계좌와 합성 거래 데이터로 기능을 확인합니다.

## 주요 기능

| 영역        | 구현 내용                                                                      |
| ----------- | ------------------------------------------------------------------------------ |
| 인증        | 이메일 회원가입·로그인, JWT와 HttpOnly 쿠키 기반 서버 세션, 만료·갱신·로그아웃 |
| 계좌        | KRW 계좌 개설, 고유 12자리 계좌번호, 계좌명 변경, 목록·상세 조회               |
| 거래        | 본인 계좌 간 송금, 개발용 가상 충전, 원장 기록, 중복 요청 재처리와 결과 확인   |
| 마이데이터  | 월별 소비, 카테고리·소비처·일별 추이, 거래 조건 검색, 가상 소비 데이터 생성    |
| 소비 리포트 | 전월 비교·절약 가정, 근거 수치 검증, 생성 결과 저장·재사용·이력 조회           |
| 금융 도우미 | 본인 금융 데이터·FAQ 질문, 후속 질문, 대화 종료 요약과 이전 대화 조회          |

금액은 서버에서 정수·`Decimal`, 웹에서 문자열·`BigInt`로 처리합니다.
외부 은행 연계, 타인 송금, 이메일 인증·비밀번호 재설정·로그인 요청 빈도 제한은 아직 지원하지 않습니다.

## 실행 화면

로그인부터 금융 데이터 조회·분석까지 주요 화면을 소개합니다.
현재는 화면별 사진을 추가할 자리를 마련해 두었습니다.

사진은 `docs/images/`에 아래 각 항목의 파일명으로 저장하세요.
해당 항목의 이미지 구문을 감싼 `<!--`와 `-->`를 제거하면 GitHub README에 사진이 표시됩니다.
JPG 등 다른 형식을 사용하면 이미지 구문의 확장자도 함께 변경하세요.

### 로그인

이메일과 비밀번호로 로그인하는 화면입니다.

![로그인 화면](https://github.com/user-attachments/assets/0d720b46-e54f-45e9-810c-4545b425f9fb)

### 회원가입

새 사용자 계정을 생성하는 화면입니다.

![회원가입 화면](https://github.com/user-attachments/assets/1448cfb1-fd5d-4df9-b0eb-88e6db417bb3)


### 메인 대시보드

계좌와 총 잔액, 로그인 세션 상태를 확인하는 화면입니다.

![메인 대시보드 화면](https://github.com/user-attachments/assets/226f121b-2ddf-4636-8acb-965244b7d404)

![메인 대시보드 화면](https://github.com/user-attachments/assets/2a79e49d-8032-443a-9ee8-cc7867a04537)

![메인 대시보드 화면](https://github.com/user-attachments/assets/707ef5d0-e254-4ac7-a42d-efa4622bb9aa)

### 내 계좌

본인 계좌 목록과 계좌 정보를 조회하는 화면입니다.

![내 계좌 화면](https://github.com/user-attachments/assets/4dc542ad-4156-4db2-a665-05ef0941462e)

![내 계좌 화면](https://github.com/user-attachments/assets/eedfbaca-0851-4de1-8589-79b7975f7bef)


### 이체

본인 계좌 간 송금 내용을 입력하고 확인하는 화면입니다.

![이체 화면](https://github.com/user-attachments/assets/be0ff7e0-2d26-4ad9-8b75-622afde12365)

![이체 화면](https://github.com/user-attachments/assets/525162e0-c66a-47a9-8d46-1acd71b940ac)

![이체 화면](https://github.com/user-attachments/assets/fa631a63-07c2-44f6-9a20-b1357eab9bf9)


### 마이데이터

월별 소비와 카테고리·소비처·기간별 추이를 확인하는 화면입니다.


![마이데이터 화면](https://github.com/user-attachments/assets/e8fee430-fe94-4cda-8c48-52b62f6756c4)

![마이데이터 화면](https://github.com/user-attachments/assets/adf2437a-50e2-4de6-8e19-07cd1817e3fd)

![마이데이터 화면](https://github.com/user-attachments/assets/a651ce2c-8ad5-4dda-bd7f-5bdbe85c2fb3)

![마이데이터 화면](https://github.com/user-attachments/assets/fed5fca4-0915-4f6c-b6f0-8f3a91cd31b7)

![마이데이터 화면](https://github.com/user-attachments/assets/2fdbde69-37bd-46b6-b3ce-dca2191bdd74)


### 소비 리포트

저장된 소비 리포트와 작성 이력을 확인하는 화면입니다.

![소비 리포트 화면](https://github.com/user-attachments/assets/dfe746db-9823-4c57-aac3-37f4b24bdf48)


![소비 리포트 화면](https://github.com/user-attachments/assets/a3dfebee-69a6-4c58-8a9e-05579003ee24)


### 내 정보

회원 정보와 본인 계좌 요약을 확인하는 화면입니다.

![내 정보 화면](https://github.com/user-attachments/assets/9cf9122c-5c49-4f64-a669-54815cf0e892)

### 이용안내

서비스 이용 방법과 FAQ를 검색하는 화면입니다.

![내 정보 화면](https://github.com/user-attachments/assets/f8100638-88ec-4c40-bd8b-4510ed92fcb9)

### 챗봇

본인 금융 데이터를 질문하고 답변과 이전 대화를 확인하는 화면입니다.

![챗봇 화면](https://github.com/user-attachments/assets/92d7b336-a061-4b34-92ca-a1567b8a78da)

![챗봇 이전 대화 화면](https://github.com/user-attachments/assets/476f54b3-5918-4044-9826-11cbabcecccb)


## 기술 구성

| 역할      | 기술                                                               |
| --------- | ------------------------------------------------------------------ |
| 웹        | React 19, TypeScript, Vite, React Router                           |
| API       | Python 3.14 이상, FastAPI, Pydantic Settings                       |
| 저장소    | PostgreSQL 18, SQLAlchemy 비동기 세션, Alembic                     |
| 대화 상태 | Redis 8.2, 종료 문답·요약은 PostgreSQL에 보관                      |
| 로컬 AI   | Ollama, 기본 모델 `qwen3:4b`                                       |
| 검사      | pytest, Ruff, mypy, Node.js 기본 테스트 러너, TypeScript, Prettier |

브라우저는 `/api`로 요청하고, 개발 중에는 Vite가 FastAPI로 전달합니다.
API는 PostgreSQL의 사용자·계좌·원장을 조회하며 Redis에서 활성 대화를 관리합니다.
챗봇·리포트는 허용된 조회 도구로 얻은 사실을 모델에 전달합니다.
모델 서버에는 DB 접속 권한을 제공하지 않습니다.

## 폴더별 안내

각 폴더의 구조·책임·개발 명령은 아래 README에서 확인할 수 있습니다.

| 폴더                                                                        | 안내                                            |
| --------------------------------------------------------------------------- | ----------------------------------------------- |
| [`backend/`](backend/README.md)                                             | API 실행·설정, 인증·계좌 계약과 DB 운영         |
| [`backend/api/`](backend/api/README.md)                                     | 라우터·인증·리포트 서비스·LLM 연동              |
| [`backend/database/`](backend/database/README.md)                           | 모델·저장소·마이그레이션·시드                   |
| [`frontend/`](frontend/README.md)                                           | 웹 구조, 화면별 기능, 프록시·검사·빌드          |
| [`agent/`](agent/README.md)                                                 | 에이전트 경계와 공통 실행 구조                  |
| [`agent/chatbot/`](agent/chatbot/README.md)                                 | 질문 해석·본인 데이터 조회·답변 생성            |
| [`agent/chatbot/memory/`](agent/chatbot/memory/README.md)                   | 대화 저장·종료·요약·보관 정책                   |
| [`agent/report/`](agent/report/README.md)                                   | 리포트 근거 검증·저장·재사용                    |
| [`agent/spending/`](agent/spending/README.md)                               | 소비 계산 기준과 공유 대시보드                  |
| [`mcp/`](mcp/README.md)                                                     | 읽기 전용 리소스·도구 계약·에이전트별 허용 목록 |
| [`tests/`](tests/README.md)                                                 | 테스트 구성과 PostgreSQL·Redis 선택 통합 검사   |
| [`docs/`](docs/README.md)                                                   | 기능별 실행·설계 문서 찾아보기                  |
| [`frontend/src/features/chatbot/`](frontend/src/features/chatbot/README.md) | 챗봇 UI·대화 상태·표현 로직                     |

## 빠른 시작

아래 명령은 macOS·Linux 셸 기준입니다. 먼저 저장소를 내려받아 루트 폴더로 이동하세요.

### 1. 준비 도구

- Python 3.14 이상과 `venv`·`pip`
- Node.js 22.18 이상과 npm
- Docker 및 Docker Compose v2 — PostgreSQL·Redis 실행용
- Ollama — 모델 기반 챗봇·리포트를 사용할 경우

### 2. Python과 환경 파일 준비

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

# 기존 .env가 있으면 보존합니다.
[ -f .env ] || cp .env.example .env
```

루트 `.env`의 `POSTGRES_PASSWORD`를 로컬 개발용 비밀번호로 바꾸세요.
기존 설정이 있다면 [.env.example](.env.example)을 참고해 필요한 항목만 추가합니다.
앱은 현재 작업 디렉터리의 `.env`를 읽고, 같은 이름의 환경 변수를 우선합니다.

```bash
# 실제 키를 출력하지 않고 .env에 서명키를 추가합니다. 기존 키는 보존합니다.
python -m backend.api.auth.setup
```

`JWT_SECRET_KEY`가 없으면 회원가입·로그인과 보호 API는 `503`을 반환합니다.
DB 비밀번호와 JWT 키를 프론트엔드 설정이나 Git에 넣지 마세요.

### 3. PostgreSQL·Redis와 스키마 준비

Docker를 실행한 상태에서 저장소 루트에서 실행합니다.

```bash
docker compose -f docker-compose.yaml up -d --wait db redis
python -m alembic upgrade head
```

기본 접속 주소는 PostgreSQL `127.0.0.1:5432`, Redis `127.0.0.1:6379`입니다.
DB·Redis 데이터는 Docker의 이름 있는 볼륨에 보관됩니다.
이미 초기화한 DB 비밀번호는 `.env` 변경만으로 바뀌지 않습니다.
`REDIS_PORT`를 변경했다면 `CHAT_REDIS_URL`의 포트도 맞춰주세요.
Compose는 DB·Redis만 기동하며 웹과 API는 아래 명령으로 실행합니다.

### 4. 로컬 모델 준비

Ollama 앱 또는 서버를 실행한 후 모델을 받습니다.

```bash
ollama pull qwen3:4b
```

기본 서버는 `http://127.0.0.1:11434`입니다. 외부 AI API 키는 필요하지 않습니다.
모델을 사용하지 않으려면 루트 `.env`에 `LLM_ENABLED=false`를 설정하세요.
이 경우 규칙 기반 챗봇과 계산 기반 리포트를 제공합니다. DB와 Redis는 계속 필요합니다.
자세한 설정은 [LLM 개발 안내](docs/llm-development.md)를 참고하세요.

### 5. API 실행

가상환경을 활성화한 터미널에서 실행합니다.

```bash
python -m uvicorn backend.api.main:app --reload --host 127.0.0.1 --port 8000
```

다른 터미널에서 확인합니다.

```bash
curl --fail http://127.0.0.1:8000/api/v1/health/live
curl --fail http://127.0.0.1:8000/api/v1/health/ready
```

정상 응답은 `{"status":"ok"}`입니다. `live`는 HTTP 응답 여부만, `ready`는 DB 연결만 확인합니다.
두 검사 모두 Redis·모델 연결이나 전체 업무 기능의 준비 상태를 보장하지 않습니다.
개발용 API 문서는 <http://127.0.0.1:8000/docs>에 있습니다.

### 6. 웹 실행

별도 터미널의 저장소 루트에서 실행합니다.

```bash
cd frontend
npm ci
npm run dev
```

<http://127.0.0.1:5173>에서 회원가입 → 로그인 → 계좌 개설 순서로 확인합니다.
기본 Vite 프록시를 사용한다면 `frontend/.env`는 없어도 됩니다.
API 주소 변경 방법은 [프론트엔드 안내](frontend/README.md)를 참고하세요.

개발용 거래 데이터는 **마이데이터 → 가상 소비 데이터 생성**에서 현재 계정에 추가할 수 있습니다.
개발용 가상 충전은 계좌 상세에서, 본인 계좌 간 송금은 **내 통장끼리 송금**에서 확인합니다.
[샘플 데이터 안내](docs/sample-spending.md)와 [송금 안내](docs/transfers.md)에 상세 동작이 있습니다.

API·웹 종료는 각 터미널에서 `Ctrl+C`입니다. DB·Redis 종료는 루트에서 다음을 실행합니다.
볼륨 데이터는 유지됩니다.

```bash
docker compose -f docker-compose.yaml stop db redis
```

## 개발 검사

가상환경을 활성화한 저장소 루트에서 실행합니다.

```bash
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy backend agent mcp
```

기본 Python 테스트는 실제 PostgreSQL·Redis·Ollama 연결 없이 실행합니다.
실제 저장소 통합 테스트는 명시적으로 선택합니다. 설정·격리 범위는 [테스트 안내](tests/README.md)에 있습니다.

```bash
RUN_POSTGRES_TESTS=1 python -m pytest -m postgres
RUN_REDIS_TESTS=1 python -m pytest -m redis
```

프론트엔드 검사:

```bash
cd frontend
npm test
npm run lint
npm run build
```

## 설정과 개발 범위

전체 설정 예시는 [.env.example](.env.example), 인증·DB 상세 계약은 [백엔드 안내](backend/README.md)에 있습니다.
개발 환경에서만 가상 데이터 생성·충전과 `/docs`, `/openapi.json`을 제공합니다.
운영 설정은 `APP_ENVIRONMENT=production`, HTTPS, 실제 origin과 프록시 구성이 필요합니다.
현재 `requirements.txt`에는 개발 도구도 포함하며, 루트 `Dockerfile`은 아직 비어 있습니다.
실제 운영 배포 절차와 이미지는 별도로 구성해야 합니다.

실제 계좌 정보·거래 기록·자격 증명을 커밋하지 않습니다.
`.env`, 가상환경, 의존성, 캐시·빌드 산출물은 [.gitignore](.gitignore)로 제외합니다.
