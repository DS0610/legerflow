# Redis 대화와 PostgreSQL 요약

[챗봇 안내](../README.md) · [에이전트 안내](../../README.md) · [프로젝트 안내](../../../README.md)

## 모듈 구조

| 파일             | 역할                                          |
| ---------------- | --------------------------------------------- |
| `config.py`      | Redis 주소·무활동·보관 기간·문답 크기 설정    |
| `models.py`      | 대화·문답·처리 상태 데이터                    |
| `redis_store.py` | Lua 기반 원자 갱신·활성 대화·처리 예정 인덱스 |
| `service.py`     | 질문 저장·중복 요청·대화 종료의 업무 흐름     |
| `summary.py`     | 종료 대화의 모델·규칙 기반 요약               |
| `worker.py`      | 무활동 종료·요약·PostgreSQL 보관·실패 재시도  |

## 저장 방식

진행 중 문답은 Redis에 임시 저장합니다. 종료 시 Qwen3-4B가 실제 질문·답변을 요약하고,
제목·요약·조회 조건·원본 문답을 PostgreSQL에 보관합니다. 모델 응답이 실패하면 규칙 기반 요약을 사용합니다.
사용자별 최근 종료 대화 10개만 유지하며 새 기록 저장과 오래된 기록 삭제는 같은 트랜잭션입니다.

## 동작

```mermaid
flowchart LR
  A[첫 질문] --> B[Redis 활성 대화]
  B --> C[새 대화 또는 무활동 종료]
  C --> D[원문 동결 및 요약 작업]
  D --> E[PostgreSQL 요약 커밋]
  E --> F[Redis 원문에 유예 TTL 설정]
  E --> G[이전 대화 목록]
  G --> H[제목·작성 날짜·시각 목록]
  H --> I[제목 클릭: 요약과 원본 문답]
  D -->|실패 시 원문 유지| D
```

- 창 닫기·새 대화·대화 종료 버튼은 현재 세션을 종료합니다. 진행 중 답변은 저장 후 종료합니다.
- 브라우저 탭 종료·새로고침·화면 이동은 종료 요청 전달을 보장할 수 없어 무활동 종료로 처리합니다.
- 미확정 요청이 있으면 재시도·대화 불러오기로 결과를 확인하기 전에는 강제로 종료하지 않습니다.
- 새 대화는 기존 대화를 동결합니다. 빈 화면을 열기만 해서는 저장하지 않고 첫 질문을 수신할 때 Redis 세션을 예약합니다.
- 사용자당 활성 대화는 하나입니다. 여러 탭에서 충돌하면 409를 반환하고 대화를 다시 불러오도록 안내합니다.
- 30분 무활동 시 API 수명주기에서 실행하는 작업자가 대화를 동결합니다. 요청 자체도 무활동 기한을 검사합니다.
- 요약 성공 후에만 원문에 1시간 TTL을 적용합니다. 처리 전 원문에는 TTL이 없습니다.
- 요약 저장 실패는 60초 후 재시도하며, API 프로세스가 재시작되어도 Redis의 처리 예정 목록으로 이어갑니다.
- 종료 API는 작업자를 즉시 깨웁니다. 화면의 이전 대화 목록은 4초마다 자동 갱신합니다.
- 목록은 최근 10개의 제목과 작성 날짜·시각만 표시하며 본문은 제목을 눌러 조회합니다.
- 11번째 저장 시 가장 오래된 기록을 삭제합니다. 90일 보관 기간도 적용합니다.
- 한 대화는 최대 50회 문답과 JSON 직렬화 기준 256KiB입니다. 초과 시 기존 대화를 자르지 않고 새 대화를 안내합니다.
- Redis 전체 데이터 한도는 Compose에서 256MB, `noeviction`입니다. 공간 부족 시 저장 성공으로 응답하지 않습니다.

## 실행

프로젝트 루트에서 실행합니다. 기존 `.env`의 DB·JWT 설정은 유지하세요.
Redis URL 기본값은 `redis://127.0.0.1:6379/0`이므로 기본 Compose 포트라면 추가 설정이 없어도 됩니다.

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
docker compose -f docker-compose.yaml up -d --wait db redis
python -m alembic upgrade head
python -m uvicorn backend.api.main:app --reload
```

웹은 기존처럼 `frontend`에서 `npm run dev`로 실행합니다.
`0008`은 `chat_summaries`를 생성하고, `0009`는 원본 문답과 요약 모델 필드를 추가합니다.
`0009` 적용 시 기존 기록도 사용자별 최근 10개로 정리합니다. 기존 요약만 남은 기록의 원문은 복구하지 않습니다.
새 요약은 실제 대화의 질문·답변 발췌문을 모델에 보내 생성하며 원본 문답은 별도 필드에 모두 보관합니다.
기존 메모리 대화는 자동 이전할 수 없으며 새 질문부터 저장합니다.

| 환경 변수                      | 기본값                     | 의미                        |
| ------------------------------ | -------------------------- | --------------------------- |
| `CHAT_REDIS_URL`               | `redis://127.0.0.1:6379/0` | API가 사용하는 Redis 주소   |
| `REDIS_PORT`                   | `6379`                     | Compose의 호스트 포트       |
| `CHAT_IDLE_SECONDS`            | `1800`                     | 질문이 없는 대화 종료 기준  |
| `CHAT_WORKER_INTERVAL_SECONDS` | `15`                       | 처리 예정 대화 확인 주기    |
| `CHAT_ARCHIVE_GRACE_SECONDS`   | `3600`                     | 요약 커밋 후 원문 보관 시간 |
| `CHAT_SUMMARY_RETENTION_DAYS`  | `90`                       | 요약 보관 기간              |
| `CHAT_MAX_TURNS`               | `50`                       | 대화당 문답 수              |
| `CHAT_MAX_BYTES`               | `262144`                   | 대화당 UTF-8 JSON 최대 크기 |

`REDIS_PORT`를 바꾸면 `CHAT_REDIS_URL`의 포트도 맞춥니다.
추후 API를 Compose 안에서 실행하면 Redis 주소는 `redis://redis:6379/0`입니다.
Redis는 현재 호스트 루프백에만 공개합니다. 배포 환경은 네트워크 격리와 인증·TLS 설정을 별도로 적용하세요.

## 저장과 장애 처리

`redis_store.py`의 Lua CAS로 활성 포인터·대화 버전·처리 예정 인덱스를 함께 변경합니다.
느린 응답이 종료된 대화를 되살리거나 여러 탭이 서로의 대화를 덮어쓰지 못합니다.
클라이언트는 문답마다 UUID 요청 ID를 생성하고 재시도 시 같은 ID와 본문을 유지합니다.
이미 저장된 문답은 저장 당시 응답을 반환하며 다시 조회하거나 중복 추가하지 않습니다.

작업자는 원문을 동결한 후 SQL 요약을 커밋하고, 그 다음 Redis에 보관 기한을 적용합니다.
커밋 뒤 Redis 확인 처리가 실패해도 `(user_id, conversation_id)`의 중복 방지로 안전하게 재시도합니다.
만료 알림이나 브라우저 종료 이벤트는 처리 트리거로 사용하지 않습니다.

Redis Compose 설정은 데이터 볼륨·AOF·`appendfsync everysec`를 사용합니다.
이는 무손실 보장이 아니며 장애 시 최근 약 1초의 쓰기가 유실될 수 있습니다.
볼륨 삭제 시 Redis 원문과 미처리 작업도 사라지므로 `docker compose down -v`는 사용하지 마세요.
미처리 원문이 영구 보존되는 정책이므로 장기 장애 시 메모리·처리 지연을 관찰하고 원인을 해결해야 합니다.

현재 어댑터는 단일 Redis 또는 Sentinel이 제공하는 단일 primary 연결을 대상으로 합니다.
Redis Cluster에서는 전역 처리 인덱스를 샤드별로 나누고 키를 같은 슬롯에 배치하는 추가 어댑터가 필요합니다.
API 프로세스는 여러 개여도 CAS와 SQL 중복 방지가 적용됩니다.

## API

모든 API는 기존 Bearer 인증을 사용하며 사용자 ID는 서버가 결정합니다.

| API                                                | 용도                            |
| -------------------------------------------------- | ------------------------------- |
| `GET /api/v1/chatbot/conversations/current`        | 본인의 진행 중 대화 복원        |
| `POST /api/v1/chatbot/conversations/messages`      | 문답 저장 및 같은 요청 재시도   |
| `POST /api/v1/chatbot/conversations/end`           | 대화 동결 후 요약 대상으로 등록 |
| `GET /api/v1/chatbot/conversations/summaries`      | 본인 최근 10개 제목·작성 시각   |
| `GET /api/v1/chatbot/conversations/summaries/{id}` | 본인 요약·질문·답변 상세        |

메시지 본문은 `{conversation_id, request_id, question, account_id?, resume_id?}`입니다.
클라이언트가 임의 사용자 ID·SQL·조회 context를 주입할 수 없습니다.
`resume_id`는 본인 요약으로 확인한 뒤 서버가 조회 조건을 복원합니다.
금융 사실 조회는 기존 읽기 전용 스냅샷을 유지하고, 요약 쓰기는 별도 작업자의 DB 세션에서만 수행합니다.
기존 `/chatbot/messages`는 저장 없는 금융 질의 엔진 호환 API이며, 웹 대화창은 저장 API만 사용합니다.

## 검사

```bash
python -m pytest tests/chatbot agent/chatbot/tests
RUN_REDIS_TESTS=1 python -m pytest tests/integration/test_redis_conversations.py
RUN_POSTGRES_TESTS=1 python -m pytest tests/integration/test_postgres_accounts.py -k chat
```

Redis 검사는 무작위 테스트 키 접두사만 정리하며 `FLUSHDB`를 사용하지 않습니다.
PostgreSQL 검사는 임시 스키마를 사용합니다. 실행할 개발 서비스와 연결 설정을 확인하세요.
네트워크 없는 환경의 단위 검사는 CAS 계약을 구현한 메모리 테스트 저장소를 사용하며, 실제 Lua·DB 연동 검사를 대체하지 않습니다.

공식 참고: [Redis 비동기 Python 클라이언트](https://redis.io/docs/latest/develop/clients/redis-py/),
[Redis 영속성](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/),
[키 만료 알림의 전달 제약](https://redis.io/docs/latest/develop/pubsub/keyspace-notifications/).
