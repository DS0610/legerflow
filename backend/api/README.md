# 금융 API

HTTP 요청을 인증·검증하고 금융 저장소, 에이전트와 모델 연동을 조율합니다.
[백엔드 안내](../README.md) · [프로젝트 안내](../../README.md)

## 구조

| 경로                     | 책임                                                                          |
| ------------------------ | ----------------------------------------------------------------------------- |
| `main.py`                | `create_app()`과 ASGI `app`, 라우터 등록, DB·Redis·LLM 정리, 대화 보관 작업자 |
| `core/config.py`         | `APP_NAME`, `APP_ENVIRONMENT` 검증                                            |
| `dependencies.py`        | 요청별 비동기 DB 세션 주입                                                    |
| `auth/`                  | JWT 설정·발급·검증, scrypt 해시, 쿠키·Origin 검사, 로컬 서명키 생성           |
| `routes/`                | 기능별 HTTP 입력·응답과 인증 의존성                                           |
| `application/reports.py` | 리포트 집계·생성 임대·저장·재사용·이력 조율                                   |
| `integrations/llm.py`    | Ollama의 구조화 응답, 시간 제한, 동시 요청 제한, 설정                         |
| `history_filters.py`     | 거래 검색 기간·방향·금액·문자열 입력                                          |
| `benchmark_report.py`    | 소비 리포트 성능 확인용 명령                                                  |

## 라우터별 역할

모든 라우터는 앱에서 `/api/v1` 아래에 등록합니다.

| 파일                    | 주요 경로·기능                                                    |
| ----------------------- | ----------------------------------------------------------------- |
| `auth.py`               | `/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`  |
| `users.py`              | `/users/me`: 인증 사용자 정보                                     |
| `accounts.py`           | `/accounts`: 개설·목록·상세·계좌명 변경                           |
| `transfers.py`          | `/transfers`, `/transfers/requests/{request_key}`: 송금·결과 복구 |
| `ledger.py`             | 거래 내역, 개발용 가상 충전·소비 생성, 마이데이터·소비 분석       |
| `reports.py`            | `/my-data/report`, `/my-data/reports`: 생성·새로 분석·이력        |
| `chatbot.py`            | `/chatbot/messages`: 금융 질문·FAQ 답변                           |
| `chat_conversations.py` | 활성 대화·문답·대화 종료·이전 대화                                |
| `health.py`             | `/health/live`, `/health/ready`: 프로세스·DB 연결 상태            |

읽기 전용 도구 HTTP 라우터는 [`mcp/resources/api.py`](../../mcp/resources/api.py)에 있으며 앱에서 함께 등록합니다.
정확한 요청·응답 스키마는 개발 환경의 <http://127.0.0.1:8000/docs>에서 확인합니다.

## 요청 처리 기준

인증된 사용자 ID를 서버에서 주입하고 계좌 소유권은 저장소 조회에서도 검사합니다.
로그인·갱신·로그아웃은 `X-Flow-Request: 1` 헤더를 요구합니다.
계좌 개설과 송금은 UUID `Idempotency-Key`로 중복 요청을 구분합니다.
금액은 JSON 문자열로 주고받으며 거래 규칙은 저장소와 원장에서 검증합니다.
모델이 고른 도구·인자는 [`mcp`](../../mcp/README.md)에서 다시 검증합니다.

요청 세션은 종료 시 닫고 미커밋 작업을 롤백합니다. 변경을 확정하는 업무 코드가 명시적으로 커밋해야 합니다.
모델 응답을 기다리는 동안 DB 트랜잭션을 계속 유지하지 않도록 리포트 생성 단계를 분리합니다.

## 실행과 검증

최초 준비는 [빠른 시작](../../README.md#빠른-시작)을 따릅니다. 가상환경을 활성화한 **저장소 루트**에서:

```bash
python -m uvicorn backend.api.main:app --reload --host 127.0.0.1 --port 8000
python -m pytest tests/auth tests/accounts tests/ledger tests/chatbot tests/reports
```

라우터 추가 시 `main.py`에 등록하고 인증·소유권·오류 응답·중복 요청 동작을 테스트합니다.
설정과 기존 계약은 [백엔드 안내](../README.md), 검사 범위는 [테스트 안내](../../tests/README.md)를 참고하세요.
