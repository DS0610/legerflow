# 데이터베이스

PostgreSQL 연결 설정, SQLAlchemy 모델·저장소와 Alembic 마이그레이션을 관리합니다.
[백엔드 안내](../README.md) · [프로젝트 안내](../../README.md)

## 구조

| 경로                   | 내용                                                    |
| ---------------------- | ------------------------------------------------------- |
| `config.py`            | `.env`의 `POSTGRES_*` 검증과 SQLAlchemy URL 객체 생성   |
| `session.py`           | 비동기 엔진·연결 풀·요청 세션·준비 상태 쿼리            |
| `models/base.py`       | 공통 `Base`와 제약·인덱스 이름 규칙                     |
| `models/`              | 사용자·계좌·로그인 세션·원장·대화 요약·소비 리포트 모델 |
| `repositories/`        | 인증 사용자 범위의 조회, 중복 요청, 잔액·원장 반영      |
| `migrations/env.py`    | 앱과 같은 DB 설정을 읽는 Alembic 환경                   |
| `migrations/versions/` | `0001`~`0010` 스키마 이력                               |
| `seed.py`              | 비밀번호 없는 기존 가상 사용자 2명·0원 고객 계좌        |
| `seed_persona.py`      | 가상 프로필과 소비 시나리오 생성                        |
| `seed_spending.py`     | 현재 로그인 계정에 추가할 합성 거래 생성 로직           |

## 주요 데이터와 저장소

| 모델 영역      | 데이터                                 | 저장소                                    |
| -------------- | -------------------------------------- | ----------------------------------------- |
| 사용자·인증    | `users`, `login_sessions`              | `users.py`, `sessions.py`                 |
| 계좌·개설      | `accounts`, `account_openings`         | `accounts.py`                             |
| 원장           | 분개·계좌별 증감·요청 결과·가상 프로필 | `ledger.py`                               |
| 거래·소비 조회 | 기간별 거래, 소비 집계, 챗봇 사실      | `history.py`, `spending.py`, `chatbot.py` |
| 대화 이력      | 종료 문답·요약·조회 맥락               | `chat_summaries.py`                       |
| 리포트         | 생성 근거·작성 이력·생성 임대          | `spending_reports.py`                     |

금액은 원 단위 정수와 `Decimal`로 다룹니다. 고객 계좌의 음수 잔액을 금지하며,
원장·계좌 잔액·중복 요청 결과는 DB 트랜잭션으로 함께 반영합니다.
접속 비밀번호는 루트 `.env` 또는 환경 변수로 설정하며 URL·비밀값 전체를 로그에 남기지 않습니다.

## 마이그레이션

가상환경을 활성화한 **저장소 루트**에서 실행합니다. PostgreSQL을 먼저 기동하세요.

```bash
python -m alembic current
python -m alembic heads
python -m alembic upgrade head
```

현재 최신 revision은 `0010`입니다. API는 시작할 때 스키마를 자동 생성·업그레이드하지 않습니다.
DB에 접속하지 않고 생성 SQL을 확인하려면 다음을 사용합니다. 유효한 DB 설정은 필요합니다.

```bash
python -m alembic upgrade head --sql
```

모델 추가 시 `models/__init__.py`에 가져와 메타데이터에 등록하고 의미 있는 제약 이름을 지정합니다.

```bash
python -m alembic revision --autogenerate -m "Describe the next schema change"
```

생성 파일을 직접 검토한 후 적용하세요. 이미 적용한 revision은 새로운 revision으로 변경합니다.
되돌리기는 데이터 삭제를 수반할 수 있으며, 로컬 가입 사용자가 있으면 `0002` 되돌리기는 차단됩니다.
revision별 내용·세션·트랜잭션 정책은 [백엔드 상세 안내](../README.md)에 있습니다.

## 개발 데이터

현재 로그인 사용자에게 소비 데이터를 추가하려면 개발 웹의 **마이데이터 → 가상 소비 데이터 생성**을 사용합니다.
[현재 계정 샘플 안내](../../docs/sample-spending.md)와 [페르소나 개발 안내](../../docs/mydata-development.md)를 참고하세요.
`python -m backend.database.seed`는 비밀번호 없는 기존 샘플을 생성하므로 웹 로그인 계정을 대신하지 않습니다.
시드·가상 충전·소비 데이터는 실제 은행 거래가 아닙니다.

## 검증

```bash
python -m pytest tests/unit
RUN_POSTGRES_TESTS=1 python -m pytest -m postgres
```

테스트 DB 설정·격리·권한은 [테스트 안내](../../tests/README.md)를 확인하세요.
