# FLOW 금융 도우미

[에이전트 안내](../README.md) · [프로젝트 안내](../../README.md) · [대화 저장](memory/README.md)

로그인한 사용자의 계좌·원장과 마이데이터 소비 분석을 조회해 답변합니다.
기본 모델은 로컬 Ollama의 Qwen3-4B입니다. 이용 방법 질문은 FAQ 도구로 조회합니다.
외부 AI API 키는 필요하지 않습니다. [LLM 실행 안내](../../docs/llm-development.md).

## 구성

- `agent.py`: `role`·`step-by-step`·`use_tool` 지침, LLM 도구 선택과 조회 결과 기반 답변 작성입니다.
- `../../mcp/tools/chatbot_tools.py`: 모델이 선택할 수 있는 본인 데이터 조회·FAQ 함수입니다.
- `../../mcp/resources/`: DB 조회 구현과 입력 스키마가 있는 인증 API입니다.
- `data/planner.py`: 한국어 질문을 기간·분류·소비처·금액 등의 제한된 조회 조건으로 변환합니다.
- `data/models.py`: 조회 계획, 금융 사실과 답변 타입입니다.
- `data/responder.py`: 조회된 값과 소비 분석 결과로 답변을 만듭니다.
- `knowledge/`, `services/`, `utils/`, `types/`, `index.ts`: 웹 FAQ 자료와 검색·답변 선택입니다.
- `memory/`: Redis 대화 상태·요약·보관 설정·작업자입니다.
- `tests/`: Python 질문 분류·답변 검증과 TypeScript FAQ 검증입니다.
- 화면·스타일·대화 상태는 [`frontend/src/features/chatbot/`](../../frontend/src/features/chatbot/README.md)에 있습니다.

DB 접근은 `backend/database/repositories/chatbot.py`, 인증과 HTTP 처리는
`backend/api/routes/chatbot.py`가 담당합니다.
LLM이 선택한 함수는 `mcp/tools/registry.py`가 검증한 뒤 리소스를 통해 기존 DB 저장소를 호출합니다.
소비 집계는 마이데이터 화면과 동일한 `agent/spending` 분석 함수를 재사용합니다.

## 지원 질문

| 조회                     | 예시                                             |
| ------------------------ | ------------------------------------------------ |
| 계좌·현재 잔액           | 내 잔액 얼마야? / 내 계좌번호 알려줘             |
| 회원·가상 프로필         | 내 정보 보여줘                                   |
| 월 요약                  | 지난달 소비 요약해줘                             |
| 수입·순수입·충전         | 11월 수입 / 11월 순수입 / 11월 가상 충전         |
| 소비 합계·건수·평균·최대 | 지난달 카페에 얼마 썼어?                         |
| 분류·소비처 순위         | 11월 카테고리별 비중 / 주요 소비처               |
| 날짜·월 추이             | 11월 3일 소비 / 하루 평균 소비 / 최근 6개월 추이 |
| 전월 비교                | 11월 소비 전월 대비 / 지난달보다 소비 늘었어?    |
| 거래 목록                | 11월 최근 5건 1만원 이상 출금 내역               |
| 특정 소비처              | 지난달 '가상 카페'에서 얼마 썼어?                |

질문에 월을 생략하면 지난달(완료된 월)을 조회합니다. 전월 비교만 물으면 이번 달과 지난달의 같은 경과 일수를 비교합니다.
`2026년 11월`, `2026-11`, `11월`, `이번 달`, `지난달`, `오늘`, `어제`를 지원합니다.
계좌명 또는 전체 계좌번호로 범위를 좁힐 수 있습니다. 계좌 상세 화면에서는 “이 통장 소비”로 해당 계좌를 조회합니다.
“지난달 카페 소비” 뒤에 “그럼 이번 달은?”이라고 물으면 분류 조건을 유지합니다.
현재 잔액은 과거 월말 잔액과 구별해 표시하고, 특정 계좌 조회 시 계좌명과 번호를 표시합니다.

LLM이 질문을 해석하되 도구는 정해진 조회 유형만 지원합니다.
임의 기간·복수 분류·임의 두 달 비교 등은 조건을 다시 안내합니다.
거래 내역은 한 번에 최대 20건, 소비처 순위는 최대 5곳을 표시합니다.
소비 집계에서 이체·가상 충전·기초 잔액은 제외하고 수입에서도 이체와 충전을 제외합니다.
기록이 없거나 비교 근거가 부족하면 추측하지 않습니다. 예산·미래 지출·소비 원인을 추정하지 않습니다.

## API와 대화 상태

`POST /api/v1/chatbot/messages`는 Bearer 인증과 `{question, context?, account_id?}`를 받습니다.
답변은 `{kind, paragraphs, link, source, as_of, context, ...}`입니다.
후속 질문의 context는 조회 조건일 뿐이며, 계좌 소유권을 매 요청마다 다시 검사합니다.
사용자 ID·SQL을 요청으로 받지 않고 모든 조회에 인증된 본인 ID를 적용합니다.
계좌가 없거나 다른 사람 소유인 경우 모두 같은 404 응답입니다.
한 번의 답변은 PostgreSQL의 일관된 읽기 전용 스냅샷에서 생성합니다.
이체·충전·변경을 실행하지 않으며 DB 오류도 내부 정보를 노출하지 않고 재시도 안내로 표시합니다.

앱은 로그인 사용자별로 대화창을 유지하므로 화면을 이동해도 대화가 남습니다.
대화 원문은 Redis에 임시 저장하고 종료 후 LLM 요약·조회 조건·원본 문답을 PostgreSQL에 보관합니다.
창 닫기·새 대화·대화 종료 또는 무활동 만료 시 저장합니다. 이전 대화는 사용자별 최근 10개의
제목·작성 날짜·시각을 표시하며 제목을 누르면 요약과 당시 문답을 확인합니다.
브라우저 저장소에는 대화 원문을 보관하지 않습니다. 질문과 필요한 조회 결과는 설정된 모델 서버에 보냅니다.
기본 모델 서버는 로컬 Ollama입니다. 로그아웃·사용자 변경 시 화면의 이전 응답을 버리며
재로그인하면 본인 대화를 복원합니다.
[대화 저장 구조·실행 방법·보관 정책](memory/README.md)을 참고하세요. 답변의 기간·출처·조회 시각도 표시합니다.
새로 조회하려면 질문을 다시 보내세요. 과거 답변은 조회 당시 값입니다.

## 검사

프로젝트 루트:

```bash
.venv/bin/python -m pytest agent/chatbot/tests tests/ledger/test_chatbot_api.py tests/ledger/test_chatbot_repository.py
.venv/bin/mypy backend agent/spending agent/chatbot
node --test agent/chatbot/tests/knowledge.test.ts
```

실제 DB를 사용할 수 있는 로컬 환경에서는 격리된 스키마의 PostgreSQL 통합 검사도 실행할 수 있습니다.
실행 전 개발 DB 설정을 확인합니다.

```bash
RUN_POSTGRES_TESTS=1 .venv/bin/python -m pytest tests/integration/test_postgres_accounts.py -k chatbot
cd frontend
npm test
npm run lint
npm run build
```

외부 AI API 키는 필요 없습니다. 대화 저장 기능을 사용하려면 Redis 실행·의존성 설치·`alembic upgrade head` 적용 후 API 서버를 재시작하세요.
