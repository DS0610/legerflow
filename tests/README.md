# 테스트

금융 API·도메인 규칙·인증·설정과 저장소 통합을 검증합니다.
금액 정밀도, 계좌 소유권, 중복 요청, 실패 후 재시도와 잔액·원장 불변식을 다룹니다.
[프로젝트 안내](../README.md) · [백엔드 안내](../backend/README.md)

## 구조와 검사 범위

| 경로           | 주요 내용                                                 |
| -------------- | --------------------------------------------------------- |
| `conftest.py`  | 공통 테스트 설정·픽스처                                   |
| `unit/`        | 앱·DB 설정, 세션 수명주기, 시드와 날짜 경계               |
| `auth/`        | JWT·회원가입·로그인, 서명키 준비, HttpOnly 쿠키·서버 세션 |
| `accounts/`    | 계좌 개설·목록·상세·계좌명·소유권 API                     |
| `ledger/`      | 금액 검증·분개·송금·가상 소비·거래 검색·챗봇 조회         |
| `chatbot/`     | 대화 상태·요약·보관·API·작업자·LLM 대체 응답              |
| `reports/`     | 리포트 생성·검증·재사용·API·성능 측정 로직                |
| `integration/` | 앱 시작·준비 상태와 실제 PostgreSQL·Redis 동작            |

소비 계산·질문 분류의 별도 테스트는 [`agent/spending/tests`](../agent/spending/tests/)와
[`agent/chatbot/tests`](../agent/chatbot/tests/)에 있습니다. 루트 pytest 설정이 두 경로도 수집합니다.

## 기본 Python 검사

[최초 설치](../README.md#빠른-시작)로 의존성을 준비하고 가상환경을 활성화한 **저장소 루트**에서 실행합니다.

```bash
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy backend agent mcp
```

기본 테스트는 합성 설정·데이터와 대체 객체를 사용하며 실제 PostgreSQL·Redis·Ollama는 필요하지 않습니다.
실제 저장소 테스트는 선택 환경 변수가 없으면 건너뜁니다.
`python -m pytest tests/ledger`처럼 폴더를 지정해 범위를 좁힐 수 있습니다.

## PostgreSQL 통합 검사

로컬 개발·테스트용 DB를 사용합니다. 루트 `.env`의 `POSTGRES_*` 설정으로 접속하며,
임시 테이블·테스트 스키마를 생성하고 정리합니다. 마이그레이션 검사는 스키마 생성 권한이 필요합니다.

```bash
docker compose -f docker-compose.yaml up -d --wait db
RUN_POSTGRES_TESTS=1 python -m pytest -m postgres
```

제약조건·마이그레이션·세션 정리·소유권·동시 개설·거래·리포트 저장을 실제 DB에서 확인합니다.
실제 사용자·운영 거래가 있는 DB를 테스트 대상으로 사용하지 않습니다.

## Redis 통합 검사

```bash
docker compose -f docker-compose.yaml up -d --wait redis
RUN_REDIS_TESTS=1 python -m pytest -m redis
```

기본 테스트 주소는 `redis://127.0.0.1:6379/0`입니다. 다른 포트·DB를 쓰려면 환경 변수
`CHAT_TEST_REDIS_URL`을 지정하세요. 앱의 `CHAT_REDIS_URL`과는 별개의 테스트 설정입니다.
고유 접두사의 키로 Lua 원자 처리·대화 충돌을 검사하고 해당 키만 정리합니다. `FLUSHDB`는 사용하지 않습니다.

## 프론트엔드·공유 TypeScript 검사

```bash
cd frontend
npm ci
npm test
npm run lint
npm run build
```

Node.js 기본 테스트 러너로 API 계약·인증 상태·요청 키·검색 조건·챗봇 표현·FAQ를 검사합니다.
`lint`는 TypeScript와 Prettier 검사이며 `build`는 타입 검사와 Vite 빌드입니다.
이 명령들은 실제 브라우저 E2E 검사를 수행하지 않습니다.
화면에서 회원가입·로그인·계좌 생성·송금·마이데이터·대화 이력 흐름도 확인하세요.

새 테스트에는 합성 데이터만 사용합니다. 거래 변경에는 성공·실패·중복 요청과 원장·잔액 일치 조건을 함께 확인합니다.
