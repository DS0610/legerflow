# 백엔드

FastAPI 기반 금융 API와 PostgreSQL 저장 계층입니다. 인증, 계좌, 원장, 본인 계좌 간 송금,
소비 분석·리포트, 챗봇 HTTP 요청을 처리합니다.

[프로젝트 안내](../README.md) · [API 구조](api/README.md) · [데이터베이스 구조](database/README.md) · [테스트 안내](../tests/README.md)

## 구조와 책임

```text
backend/
├── api/
│   ├── main.py           # 앱 생성, 라우터 등록, 연결·작업자 수명주기
│   ├── core/             # APP_* 설정
│   ├── auth/             # JWT, 비밀번호 해시, 서버 세션·쿠키
│   ├── routes/           # HTTP 입력·응답과 인증 의존성
│   ├── application/      # 소비 리포트 생성·저장 조율
│   ├── integrations/     # Ollama 클라이언트와 LLM_* 설정
│   ├── dependencies.py   # 요청별 DB 세션
│   └── history_filters.py
└── database/
    ├── config.py         # POSTGRES_* 설정
    ├── session.py        # 비동기 엔진·세션·연결 검사
    ├── models/           # SQLAlchemy 모델과 공통 제약 이름
    ├── repositories/     # 소유권을 적용하는 조회·원장 처리
    ├── migrations/       # Alembic 환경과 스키마 변경 이력
    ├── seed.py           # 기존 가상 사용자·0원 계좌
    ├── seed_persona.py   # 페르소나 샘플 데이터
    └── seed_spending.py  # 현재 계정의 가상 소비 데이터
```

라우터는 인증과 입력을 검증하고 애플리케이션 서비스·저장소 함수를 호출합니다.
소비 계산과 모델 기반 응답은 [agent](../agent/README.md), 조회 도구는 [mcp](../mcp/README.md)에 있습니다.

## 실행과 검사

최초 설치·환경 파일·DB와 Redis 기동은 [최상위 빠른 시작](../README.md#빠른-시작)을 따릅니다.
아래 명령은 가상환경을 활성화한 뒤 **저장소 루트**에서 실행합니다.

```bash
python -m alembic upgrade head
python -m uvicorn backend.api.main:app --reload --host 127.0.0.1 --port 8000
```

개발 API 문서: <http://127.0.0.1:8000/docs>.
현재 Compose는 DB와 Redis만 실행하며, API는 호스트에서 실행합니다. 루트 `Dockerfile`은 아직 비어 있습니다.

```bash
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy backend agent mcp
```

서비스 연결이 필요한 선택 테스트와 검사 범위는 [테스트 안내](../tests/README.md)를 참고하세요.

## 상세 개발 계약

아래 내용은 저장소 루트에서 실행하는 명령과 경로를 기준으로 설명합니다.

## 환경 설정

애플리케이션은 현재 작업 디렉터리의 `.env`를 읽고, 같은 이름의 환경 변수가 있으면 우선합니다.
기존 `.env`를 덮어쓰지 말고 `.env.example`에서 필요한 항목만 추가하세요.
앱 시작에는 `POSTGRES_PASSWORD`를 포함한 유효한 DB 설정이 필요합니다.
실제 DB 연결은 세션에서 쿼리를 실행할 때 시작합니다.

| 변수              | 기본값                         | 용도                                        |
| ----------------- | ------------------------------ | ------------------------------------------- |
| `APP_NAME`        | `Financial Transaction System` | API 문서의 서비스 이름                      |
| `APP_ENVIRONMENT` | `development`                  | `development`, `test`, `production` 중 선택 |

개발 환경에서만 `/docs`와 `/openapi.json`을 제공합니다.
잘못된 환경 이름은 시작 시 검증 오류로 거절합니다.
설정값과 비밀값을 상태 API에 노출하지 않습니다.

### DB 접속 설정

`backend/database/config.py`의 `DatabaseSettings`가 동일한 `.env`에서 아래 값을 읽습니다.
환경 변수가 `.env`보다 우선하며, 비밀번호가 없거나 비어 있으면 검증에 실패합니다.

| 변수                | 기본값                         | 용도                         |
| ------------------- | ------------------------------ | ---------------------------- |
| `POSTGRES_HOST`     | `127.0.0.1`                    | DB 서버 주소                 |
| `POSTGRES_PORT`     | `5432`                         | DB 접속 포트, 1~65535        |
| `POSTGRES_DB`       | `financial_transaction_system` | 데이터베이스 이름            |
| `POSTGRES_USER`     | `fts_dev`                      | 접속 사용자                  |
| `POSTGRES_PASSWORD` | 없음, 필수                     | DB 초기화 시 설정한 비밀번호 |

로컬 API에서는 공개된 호스트 포트를 사용합니다. 추후 API를 Compose에서 실행하면
`POSTGRES_HOST=db`, `POSTGRES_PORT=5432`로 설정합니다.
이미 생성된 DB의 비밀번호는 `.env` 변경만으로 바뀌지 않습니다.

```python
from backend.database.config import DatabaseSettings

settings = DatabaseSettings()
url = settings.sqlalchemy_url
```

설정 생성은 DB 연결을 시도하지 않습니다. SQLAlchemy 엔진에 `url` 객체를
직접 전달합니다. 문자열로 바꾸면 비밀번호가 마스킹되므로 연결에 사용하지 않습니다.
비밀번호는 `SecretStr`로 관리하며 설정·연결 URL 전체를 로그로 남기지 않습니다.

## 자체 회원가입·로그인

외부 인증 서비스 가입 없이 이메일·비밀번호로 회원가입하고 로그인합니다.
비밀번호는 salt를 포함한 scrypt 해시로 저장하고, 로그인 성공 시 15분 유효한 HS256 JWT를 발급합니다.
기존 `OIDC_*` 설정은 더 이상 사용하지 않습니다.

저장소 루트에서 다음을 실행합니다. 키 생성 명령은 기존 `.env` 항목과 서명키를 보존하며
키가 없을 때만 안전한 무작위 값을 추가합니다. 키를 화면에 출력하지 않습니다.

```bash
python -m backend.api.auth.setup
alembic upgrade head
python -m uvicorn backend.api.main:app --reload
```

`JWT_SECRET_KEY`가 없으면 보호 API와 회원가입·로그인은 `503`으로 닫힙니다.
서명키는 최소 32바이트이고 Git이나 프론트엔드에 넣지 않습니다.
`JWT_ISSUER`, `JWT_AUDIENCE`는 각각 `financial-transaction-system`,
`financial-transaction-api`가 기본값입니다. 외부 URL을 발급받을 필요가 없습니다.
`JWT_ACCESS_TOKEN_MINUTES`는 1~60분 범위이며 기본값은 15분입니다.
서버 로그인 세션은 기본 30분 미사용(`JWT_IDLE_TIMEOUT_SECONDS=1800`) 또는
최초 로그인 후 2시간(`JWT_SESSION_MAX_SECONDS=7200`)에 만료됩니다.
설정이나 키 변경 후 서버를 재시작합니다. 키 변경 시 기존 토큰은 무효화됩니다.

<http://127.0.0.1:8000/docs>에서 아래 API를 순서대로 실행할 수 있습니다.

| API                          | JSON 요청           | 결과                                               |
| ---------------------------- | ------------------- | -------------------------------------------------- |
| `POST /api/v1/auth/register` | `email`, `password` | `201`, 사용자 정보                                 |
| `POST /api/v1/auth/login`    | `email`, `password` | `200`, `access_token`, `token_type`, `expires_in`  |
| `POST /api/v1/auth/refresh`  | HttpOnly 세션 쿠키  | 세션 확인 후 새 액세스 토큰과 만료 시각            |
| `POST /api/v1/auth/logout`   | HttpOnly 세션 쿠키  | `204`, 서버 세션 취소 및 쿠키 삭제                 |
| `GET /api/v1/users/me`       | Bearer 토큰 헤더    | 본인 `id`, `email`, `role`, `status`, `created_at` |

회원가입·로그인 요청 예시입니다. 예시 비밀번호는 테스트용입니다.

```json
{
  "email": "demo@example.com",
  "password": "example-password-12345"
}
```

회원가입 비밀번호는 6~128자이고 공백을 제거하거나 잘라내지 않습니다.
이메일은 기본 ASCII 이메일 형식을 검사하고 앞뒤 공백 제거·소문자 변환 후 저장합니다.
이메일 소유권을 확인하는 메일은 아직 발송하지 않습니다.
중복 이메일은 `409`, 입력 오류는 `422`이며 응답에 비밀번호 원문이나 해시를 포함하지 않습니다.
역할 입력은 허용하지 않으며 모든 회원가입은 `CUSTOMER` 역할로 생성합니다.
계좌는 자동 생성하지 않습니다.

로그인에서 이메일 없음·비밀번호 불일치·비활성 사용자는 같은 `401` 응답을 반환합니다.
발급된 토큰을 Swagger UI의 **Authorize**에 입력한 후 본인 정보를 조회하세요.
서버는 서명·만료·발급자·대상을 확인하고 토큰의 사용자 UUID로 DB를 조회합니다.
토큰 조회로 새 사용자를 자동 생성하지 않습니다. 비활성 사용자의 기존 토큰도 `403`으로 차단합니다.

로그인 시 무작위 세션 토큰을 `flow_session` HttpOnly 쿠키로 전달합니다.
DB의 `login_sessions`에는 토큰의 SHA-256 해시와 사용자·최근 요청·최대 만료·취소 시각만 저장합니다.
원문 세션 토큰을 JSON으로 반환하거나 DB에 저장하지 않습니다. 액세스 JWT도 DB에는 저장하지 않습니다.
액세스 JWT의 `sid`로 매 요청마다 서버 세션을 검사하므로 로그아웃 후 기존 JWT도 사용할 수 없습니다.
새로고침 시 웹은 쿠키로 세션을 복원하고, 액세스 토큰은 계속 메모리에서만 관리합니다.

쿠키는 `HttpOnly`, `SameSite=Strict`, `Path=/api/v1/auth`이고 Domain을 지정하지 않습니다.
`Max-Age`와 `Expires`를 생략한 브라우저 세션 쿠키이며 운영 환경에서는 `Secure`를 적용합니다.
브라우저의 세션 복원 기능은 종료 후 쿠키를 복원할 수 있으므로 종료 이벤트만으로 로그아웃을
보장하지 않습니다. 모든 보호 API와 갱신 API에서 서버의 미사용·최대 만료를 강제합니다.
이 시간은 프로젝트의 초기 운영 정책이며 관련 설정으로 조정할 수 있습니다.

로그인·갱신·로그아웃에는 `X-Flow-Request: 1` 헤더가 필요합니다.
브라우저 Origin과 Fetch Metadata를 검사해 다른 사이트의 쿠키 인증 요청을 차단합니다.
웹은 자동으로 이 헤더를 전송합니다. Swagger UI나 curl 테스트에서도 해당 헤더를 지정하세요.
운영 웹은 같은 origin에서 API를 프록시하고, 필요 시 `JWT_ALLOWED_ORIGINS`에 실제 origin을
JSON 배열로 설정합니다. 운영 환경에서는 `APP_ENVIRONMENT=production`과 HTTPS를 사용합니다.

웹의 사용자 입력·스크롤을 활동으로 간주합니다. 최근 활동이 있을 때만 세션 갱신 요청을 보내며,
숨겨진 탭의 무조건적인 폴링으로 로그인 시간을 늘리지 않습니다. 서버는 실제 요청 시각을 기준으로
미사용 시간을 확인합니다. 대시보드는 남은 시간과 시간 연장 버튼을 제공합니다.
여러 탭은 같은 origin의 BroadcastChannel로 활동과 명시적 로그아웃을 공유합니다.
서버 로그아웃에 실패하면 완료로 표시하지 않고 재시도 안내를 표시합니다.

비밀번호 재설정, 이메일 인증, 로그인 요청 빈도 제한은 후속 기능입니다.

## 계좌 개설·조회

먼저 `alembic upgrade head`로 `0010`까지 적용하고 API를 재시작합니다.
로그인한 뒤 웹의 **내 계좌 → 계좌 개설**에서 생성하고 목록·상세 화면을 확인하세요.
계좌 상세의 **계좌명 변경**에서 별명을 수정합니다. 이름이 없는 계좌의 기본값은 `나의 통장 · 끝 4자리`입니다.
기존에 지정한 이름은 유지하며 변경한 이름은 대시보드·계좌 목록·마이데이터에도 반영됩니다.
실제 은행과 연결되지 않는 내부 개발용 계좌이며, 원화·초기 잔액 0원으로 생성됩니다.
계좌번호는 DB 시퀀스로 발급하는 고유한 12자리 숫자 문자열입니다. 대시보드·목록·상세에 전체 번호를 표시합니다.
기존 계좌에도 번호를 부여하며 이전 개설 요청을 재시도해도 같은 번호를 반환합니다.
내부 UUID는 API 경로와 관계 연결에 유지합니다. 번호는 사용자가 지정할 수 없으며 연속 발급을 보장하지 않습니다.
소유자는 인증 사용자로 결정하며 소유자·잔액·계좌 종류를 요청으로 지정할 수 없습니다.

| API                           | 요청                                                      | 결과                                        |
| ----------------------------- | --------------------------------------------------------- | ------------------------------------------- |
| `POST /api/v1/accounts`       | Bearer 토큰, UUID `Idempotency-Key`, `{"currency":"KRW"}` | `201`, 생성 계좌                            |
| `GET /api/v1/accounts`        | Bearer 토큰, 선택 `limit`·`cursor`                        | `items`, `next_cursor`                      |
| `GET /api/v1/accounts/{id}`   | Bearer 토큰                                               | 소유 계좌 정보, 미존재·타인 계좌 모두 `404` |
| `PATCH /api/v1/accounts/{id}` | Bearer 토큰, `{"display_name":"여행 통장"}`               | 본인 계좌명 변경, 1~60자                    |

목록은 생성 시각·ID 내림차순이며 기본 20개, 최대 100개입니다. `next_cursor`가 있으면
다음 조회의 `cursor`로 전달합니다. 잔액은 정밀도를 위해 JSON 문자열로 반환하고 웹에서도
`BigInt`로 원 단위를 표시합니다. 모든 계좌 응답은 `Cache-Control: no-store`를 사용합니다.

개설 키는 사용자별로 구분하며 생성 결과와 계좌를 하나의 DB 트랜잭션으로 저장합니다.
동일 사용자·동일 키의 재요청은 최초 응답을 다시 반환하고, `Idempotency-Replayed: true`로 표시합니다.
다른 키는 새 개설 요청이므로 새 계좌를 만듭니다. 재시도할 때 키를 바꾸지 마세요.
웹은 진행 중인 요청 UUID만 사용자별 `sessionStorage`에 보관해 새로고침 후에도 같은 키로
재시도합니다. 토큰·계좌·금액은 저장하지 않습니다. 저장소 사용이 차단되면 개설을 중단합니다.
계좌 상세에서 거래 내역과 개발 환경 전용 가상 충전을 지원합니다. 본인 계좌 간 송금은 좌측 **내 통장끼리 송금**에서 이용합니다. 타인 송금·계좌 상태 변경은 후속 기능입니다.
입력·최종 확인·결과 복구와 API 계약은 [송금 개발 안내](../docs/transfers.md)를 참고하세요.

현재 계정의 소비가 비어 있으면 개발 환경의 **마이데이터 → 가상 소비 데이터 생성**에서
샘플 통장과 6개월 더미 거래를 DB에 추가할 수 있습니다. [생성 안내](../docs/sample-spending.md)를 참고하세요.

## 상태 API 범위

`GET /api/v1/health/live`는 프로세스의 HTTP 응답 여부만 확인합니다.
PostgreSQL을 실행하지 않아도 응답하며, DB 연결 성공이나 거래 처리 준비를 의미하지 않습니다.
`GET /api/v1/health/ready`는 실제 `SELECT 1` 쿼리로 DB 연결을 확인합니다.
정상일 때 HTTP `200`과 `{"status":"ok"}`, 연결 실패·시간 초과 시
HTTP `503`과 `{"status":"unavailable"}`을 반환합니다. 내부 예외나 접속 정보는 반환하지 않습니다.
준비 상태 검사는 3초 제한이며, 연결 정리 시간 때문에 전체 응답은 더 걸릴 수 있습니다.

```bash
curl -i http://127.0.0.1:8000/api/v1/health/ready
```

## 세션과 트랜잭션

앱 수명주기당 엔진과 연결 풀을 하나 만들고 종료 시 `dispose()`로 정리합니다.
요청에서 `backend.api.dependencies.DatabaseSession`을 주입받으면 독립된 세션이 제공됩니다.
오류·취소 시 롤백하며 요청 종료 시 세션을 닫습니다.
정상 종료라도 커밋하지 않은 작업은 버려지므로 업무 서비스가 `await session.commit()`을
명시적으로 호출해야 합니다. 이미 커밋된 작업은 이후 예외로 되돌릴 수 없습니다.
여러 동시 작업에서 하나의 세션을 공유하지 않습니다.

DB 엔진은 `echo=False`, `hide_parameters=True`를 사용합니다.
SQL 실행 시 비밀값을 SQL 문자열에 직접 삽입하지 말고 바인드 파라미터를 사용합니다.

## 스키마 마이그레이션

저장소 루트에서 Alembic을 실행합니다. `alembic.ini`에는 접속 정보가 없으며,
`backend/database/migrations/env.py`가 기존 `DatabaseSettings`로 `.env`를 읽습니다.
실행 중인 API 서버는 필요하지 않지만, 온라인 명령에는 PostgreSQL이 필요합니다.

```bash
alembic current
alembic heads
alembic upgrade head
```

첫 revision `0001`은 `users`, `accounts`와 소유자 조회 인덱스·제약조건을 생성합니다.
`0002`는 이메일·비밀번호 해시 필드와 고유 제약을 추가합니다.
`0003`은 로그인 유지와 취소를 위한 `login_sessions` 테이블을 추가합니다.
`0004`는 중복 개설 방지를 위한 `account_openings` 테이블을 추가합니다.
`0005`는 모든 계좌에 숫자 12자리의 고유 계좌번호(`account_number`)를 부여합니다.
`0006`은 원장·증감 기록·요청 결과·가상 사용자 프로필 및 계좌 표시 이름을 추가합니다.
`0007`은 이름이 없는 고객 계좌에 기본 계좌명을 붙입니다. 기존 이름은 보존합니다.
`0008`은 종료된 챗봇 대화 요약을 위한 `chat_summaries` 테이블을 추가합니다.
`0009`는 종료 대화의 원본 문답을 보관하고 사용자별 최신 10개만 남깁니다.
`0010`은 소비 리포트의 근거 수치·작성 이력과 중복 생성 방지용 임대를 저장합니다.
`upgrade head` 적용 후 `current`에 `0010 (head)`가 표시됩니다.
기존 사용자·계좌는 유지합니다. 기존 행 보존을 위한 `auth_issuer`, `auth_subject`는 nullable이며
현재 로그인 흐름에서는 사용하지 않습니다. 기존 샘플에는 로컬 비밀번호가 없으므로 새로 회원가입합니다.
API 시작 시 마이그레이션이나 `create_all()`을 자동 실행하지 않습니다.

DB 접속 없이 환경과 SQL 출력을 확인하려면 다음을 실행합니다.

```bash
alembic upgrade head --sql
```

새 ORM 모델은 `backend/database/models/base.py`의 `Base`를 상속하고,
`backend/database/models/__init__.py`에서 가져와 메타데이터에 등록합니다.
`CheckConstraint`는 `name="amount_positive"`처럼 의미 있는 이름을 명시합니다.
제약과 인덱스의 공통 이름 규칙은 Base에서 적용합니다.

모델 구현 후에는 변경 파일을 생성하고 직접 검토한 다음 적용합니다.

```bash
alembic revision --autogenerate -m "Describe the next schema change"
alembic upgrade head
alembic current
```

자동 생성 결과가 데이터 변환이나 모든 제약 변경을 처리한다고 가정하지 않습니다.
적용한 revision 파일은 수정하지 않고 새로운 revision으로 변경을 추가합니다.
개발 DB에서 `alembic downgrade base`를 실행하면 사용자·계좌 테이블과 그 데이터가 삭제됩니다.
단, 로컬 가입 사용자가 있으면 `0002` 되돌리기는 데이터 손실을 막기 위해 차단됩니다.
이미 적용한 변경을 취소할 때는 데이터 영향과 복구 계획을 먼저 검토합니다.

### 사용자·계좌와 샘플 데이터

| 테이블     | 주요 내용                                                                    |
| ---------- | ---------------------------------------------------------------------------- |
| `users`    | UUID, 고유 이메일, 비밀번호 해시, 역할, 상태, 생성 시각                      |
| `accounts` | UUID, 소유 사용자 참조, 고객·시스템 구분, KRW, 상태, 정수 원 잔액, 생성 시각 |

사용자 역할은 `CUSTOMER`, `OPERATOR`, `AUDITOR`이고 기본값은 `CUSTOMER`입니다.
이메일·비밀번호 해시는 함께 저장하며 비밀번호 평문은 저장하지 않습니다.
고객 계좌는 소유자가 필수이고 음수 잔액을 금지합니다. 시스템 계정은 소유자가 없으며 음수를
허용하지만, 별도의 시스템 계정 생성 API는 제공하지 않습니다.
잔액 기본값은 0원입니다. 원장과 함께 반영되는 개발용 가상 충전을 제공합니다. 실제 입금이나 은행 연계는 지원하지 않습니다.

마이그레이션과 샘플 데이터 입력은 별도 명령입니다. 다음은 `APP_ENVIRONMENT=development`에서만
실행되며 가상 사용자 2명과 각 사용자의 고객 계좌 1개를 생성합니다.

```bash
alembic upgrade head
python -m backend.database.seed
```

가상 인증 발급자는 `https://demo.invalid`, subject는 `demo-user-001`, `demo-user-002`입니다.
계좌는 모두 잔액 0원이며 로그인 비밀번호가 없는 기존 가상 데이터입니다.
직접 로그인하려면 회원가입 API로 별도 사용자를 만드세요.
재실행해도 같은 샘플을 중복 생성하지 않고 기존 잔액·권한을 변경하지 않습니다.
마이그레이션·API 시작 시 샘플 데이터를 자동 삽입하지 않습니다.

