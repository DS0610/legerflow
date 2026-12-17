# 로컬 LLM과 금융 에이전트 개발

## 실행

Ollama macOS 앱을 설치·실행한 뒤 프로젝트 루트에서 실행합니다.

```bash
ollama pull qwen3:4b
source .venv/bin/activate
python -m pip install -r requirements.txt
docker compose up -d --wait db redis
python -m alembic upgrade head
python -m uvicorn backend.api.main:app --reload --host 127.0.0.1 --port 8000
```

다른 터미널에서 `cd frontend` 후 `npm run dev`를 실행합니다.
새 Python 패키지나 DB 마이그레이션은 추가하지 않았습니다. 기존 `httpx`로 Ollama에 접속합니다.
모델 연결은 API 시작 시 준비되며 모델 로딩은 첫 요청에서 발생할 수 있습니다.

기본값만 사용할 때 `.env` 수정은 필요 없습니다. 필요하면 기존 파일을 유지하면서 항목만 추가합니다.

```dotenv
LLM_ENABLED=true
LLM_BASE_URL=http://127.0.0.1:11434
LLM_MODEL=qwen3:4b
LLM_TIMEOUT_SECONDS=45
LLM_MAX_CONCURRENT=1
LLM_KEEP_ALIVE_MINUTES=30
```

설정 변경 후 백엔드를 재시작합니다. 모델 API 주소는 브라우저에 전달하지 않습니다.
모델 파일은 Ollama가 관리하며 Python 환경·저장소·컨테이너 이미지에 자동 포함하지 않습니다.
`LLM_ENABLED=false`로 기존 규칙 기반 챗봇과 계산 기반 리포트를 사용할 수 있습니다.

## 흐름

`agent/chatbot/agent.py`와 `agent/report/agent.py`는 각자 역할·실행 순서·도구 허용 목록을 가집니다.
LLM이 도구를 선택하면 `mcp/tools/`의 함수가 `mcp/resources/`의 DB 조회 함수를 호출하고
실제 조회 결과를 LLM에 전달합니다.
상세한 도구 계약은 [도구 안내](../mcp/README.md)를 참고하세요.

- 챗봇: 질문·이전 조회 조건 → LLM 도구 선택 → 본인 데이터 조회 → LLM 답변 → Redis 저장.
- 리포트: 화면 선택 월 → 소비 집계·변경 확인 → 동일하면 DB 리포트 반환 → 달라지면 LLM 작성·새 버전 저장.
- 종료 대화: 작업자가 실제 질문·답변을 LLM으로 요약한 뒤 원본 문답과 함께 PostgreSQL에 보관합니다.
  모델 오류 시 규칙 기반 요약으로 대체하며 사용자별 최신 10개를 유지합니다. `0009` 마이그레이션이 필요합니다.

도구 선택·답변 작성의 두 모델 호출에 각각 대기 시간을 포함한 제한을 적용합니다.
기본값에서는 최대 약 90초와 DB 조회 시간이 걸릴 수 있어, 해당 웹 요청에만 110초 대기 시간을 적용합니다.
시간 제한을 크게 바꾸면 웹의 대기 시간도 함께 조정해야 합니다.
통신 오류·미설치 모델·잘못된 JSON·금액 생성·금지 도구 선택은 안전한 기존 결과로 대체합니다.
모델 장애를 DB 장애로 숨기지 않으며 DB 조회 실패는 503입니다.

질문 원문과 필요한 본인 데이터는 설정된 모델 서버로 전송됩니다. 기본값은 로컬입니다.
프롬프트·응답·DB 자격 증명은 애플리케이션 로그에 기록하지 않습니다.
두 에이전트의 `get_agent_role_prompt()`는 `[Persona]`, `[Step-by-Step]`, `[MCP Tools]`,
`[Report Format]`, `[Response Rules]`로 구성되며 실제 SYSTEM 프롬프트로 사용됩니다.
단계는 작업 실행 순서이며 비공개 추론 과정을 출력하도록 요청하지 않습니다.
프롬프트와 생성 응답에서 이모티콘·이모지를 제외합니다.
Qwen3는 `think=false`로 호출합니다.

## 생성 속도 확인

모델 크기는 유지합니다. 도구 선택 호출에는 역할·실행 순서·허용 도구와 JSON 출력 지시만
전달하고, 리포트 작성 형식은 문장 작성 호출에 전달합니다. 리포트 `SPEC`의
`planning_steps`에는 월 인자·허용 도구 순서만, `writing_steps`에는 조회된 근거를 읽고
필수 내용을 작성하는 순서만 넣습니다. JSON 입력은 공백을 줄여 보내며 리포트는
필수 세 근거부터 설명하고 인사·서론·맺음말·근거 반복을 생략하도록 지시합니다.
두 단계와 도구 선택 검증은 유지합니다. 프롬프트 길이와 실제 처리 토큰 수는 다르며
속도 개선 폭은 실제 모델로 측정해야 합니다.

`LLM_KEEP_ALIVE_MINUTES` 기본값은 30입니다. 마지막 요청 이후 메모리에 모델을 유지해
매번 다시 읽는 비용을 줄입니다. 첫 호출의 로딩 비용은 남아 있으며 메모리 사용량이
부담되면 값을 줄이세요. 설정 변경 후 백엔드를 재시작합니다.
프롬프트 변경으로 기존 리포트는 한 번 새로 작성하며 이후 같은 근거는 다시 DB에서 읽습니다.

`backend.api.integrations.llm` 로거를 INFO로 활성화하면 `LLM timing`에 호출별로
`schema`(ToolPlan/ReportText; 챗봇은 GroundedText), `queue_ms`, `request_ms`, `load_ms`, `prompt_ms`,
`generation_ms`가 남습니다. 시간 외에 프롬프트·응답·금융 데이터는 기록하지 않습니다.
Ollama가 시간 필드를 주지 않으면 해당 값은 `None`입니다.
`load_ms`가 크면 재로딩, `queue_ms`가 크면 다른 챗봇·요약 요청 대기,
`generation_ms`가 크면 모델 추론 시간을 먼저 확인합니다.

프롬프트 수정 후에도 속도가 같으면 프로젝트 루트에서 다음 명령으로 측정합니다.

```bash
.venv/bin/python -m backend.api.benchmark_report
```

실제 리포트 생성 함수를 합성 소비 데이터로 두 번 실행합니다. LLM의 도구 선택·본문 작성은
실행하고 DB·Redis·저장 캐시는 사용하지 않습니다. 첫 실행 전 모델을 강제로 내리지 않습니다.
콘솔에 두 단계의 시간, 입력·출력 토큰 수, 초당 생성 토큰 수, 전체 시간을 표시합니다.
실제 화면의 DB·브라우저 소요 시간은 이 측정에 포함되지 않습니다.
`fallback`은 정상 생성으로 집계하지 않고 종료 코드 2를 반환합니다.
`generation_ms`가 대부분이라면 입력 프롬프트 축소만으로는 큰 개선을 기대하기 어렵습니다.
동일 장비에서 전체 3초를 목표로 할 때 필요한 출력량과 현재 초당 생성량을 비교해야 합니다.
리포트의 본문 입력은 중복을 제외한 근거 7개로 제한하고, `ReportText` 스키마로
허용된 근거 토큰 하나와 짧은 보충문만 생성하도록 제한합니다. 문단 수는 3~6개이며,
문단별 64자 제한은 서버가 근거 토큰을 완전한 사실 문장으로 치환하기 전에 적용합니다.
실패 시 `Report fallback stage=writing reason=...`에서 `invalid_output_schema`,
`missing_required_facts`, `unbacked_number`, `unset_budget_claim` 등의 원인 코드를 확인합니다.
진단 코드에 질문·응답·거래 내역은 포함하지 않습니다.

로컬 터미널의 `ollama ps`에서 `PROCESSOR`가 GPU를 사용하는지도 확인하세요.
CPU에서 실행되면 모델 크기를 유지한 상태에서도 하드웨어가 주된 병목일 수 있습니다.
근거: [Ollama 모델 유지·GPU 확인](https://docs.ollama.com/faq),
[API 시간 필드](https://docs.ollama.com/api/chat).

## 확인

```bash
curl http://127.0.0.1:11434/api/tags
python -m pytest tests/chatbot/test_llm_agents.py
python -m pytest
ruff check .
ruff format --check .
mypy backend agent mcp
```

프론트엔드 디렉터리에서 `npm test`, `npm run lint`, `npm run build`를 실행합니다.
자동 검사는 합성 데이터와 모의 모델 응답을 사용하므로 실제 모델 품질 검증을 대체하지 않습니다.

실제 확인은 로그인 → 챗봇에서 지난달 소비 질문 → 마이데이터에서 월 변경 →
처음부터 표시된 카테고리 비교 표와 그 아래 리포트·그래프 수치 대조 순서로 진행합니다.
조회 월 기본값은 이번 달이며, 월을 바꾸면 표·리포트·거래 내역이 함께 바뀝니다.
개발 환경에서 이번 달 소비가 비어 있으면 인증된 본인에게 현재 시각까지의 더미 거래를 자동 생성합니다.
응답의 `model=qwen3:4b`와 `llm_status=generated`(챗봇), `status=generated`(리포트)를 확인합니다.
모델이 잘못된 형식으로 응답하면 `fallback`이 표시되므로 정상 LLM 응답으로 간주하지 않습니다.
전월 기록 없음·소비 없음·진행 중 월·모델 중단도 확인하세요.

리포트 저장에는 `0010` 마이그레이션이 필요합니다. 같은 월을 다시 열었을 때
`cache_status=cached`, 같은 `id`·`generated_at`인지 확인하세요. 거래가 달라지거나
**다시 분석**을 누르면 새 `id`와 작성 시각이 표시됩니다. 사이드바의 **소비 리포트**(`/spending-reports`)에서 전체 또는 선택 월의 최근 10개 작성 이력을 확인하고 저장된 상세 내용을 열 수 있습니다. 마이데이터의 **작성 이력 보기**는 현재 조회 월을 유지해서 이동합니다. 이력 조회와 상세 열람은 저장된 데이터를 읽으며 LLM을 호출하지 않습니다.
화면 조회 시 변경을 확인하며 상시 감시나 예약 생성을 하지는 않습니다.
캐시·동시 요청·모델 장애 검사는 `python -m pytest tests/reports`로 실행합니다.
실제 모델 가중치를 같은 태그로 교체하면 `LLM_MODEL_REVISION`을 바꾸고 API를 재시작하세요.
상세 계약은 [리포트 에이전트 안내](../agent/report/README.md)를 참고하세요.
