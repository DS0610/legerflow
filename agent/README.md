# 금융 에이전트

금융 사실을 계산하고 사용자 질문·리포트에 맞게 표현하는 모듈입니다.
인증·거래 변경은 [backend](../backend/README.md), 읽기 전용 도구는 [mcp](../mcp/README.md)가 담당합니다.
[프로젝트 안내](../README.md) · [로컬 LLM 실행·검증](../docs/llm-development.md)

## 구조

```text
agent/
├── runtime.py       # 공통 에이전트 명세와 프롬프트 구성
├── chatbot/         # 금융 질문·FAQ·후속 질문·대화 보관
├── report/          # 전월 비교 리포트와 근거 검증
└── spending/        # 소비 계산·사실 요약·React 대시보드
```

| 모듈              | 입력·역할                                                  | 상세 안내                                    |
| ----------------- | ---------------------------------------------------------- | -------------------------------------------- |
| `chatbot/`        | 질문·조회 맥락 → 허용 도구 선택 → 본인 금융 사실 기반 답변 | [챗봇 README](chatbot/README.md)             |
| `chatbot/memory/` | 활성 문답·종료·요약·재시도·보관 정책                       | [대화 저장 README](chatbot/memory/README.md) |
| `report/`         | 선택 월·전월 집계 → 비교·절약 가정 리포트                  | [리포트 README](report/README.md)            |
| `spending/`       | 소비 집계 → 기간·비중·평균·증감 분석과 웹 화면             | [소비 분석 README](spending/README.md)       |

## 호출 흐름

1. API가 인증 사용자와 선택 계좌·월을 확인합니다.
2. 챗봇·리포트의 `SPEC`이 역할·단계·허용 도구를 정의합니다.
3. 모델이 고른 도구·인자를 `mcp/tools/registry.py`가 검증합니다.
4. 서버가 사용자 범위를 주입해 DB를 조회하고 계산된 사실을 반환합니다.
5. 모델 응답을 검증하고 API가 화면용 응답을 만듭니다.

기본 모델은 Ollama의 `qwen3:4b`이며 외부 AI API 키는 필요하지 않습니다.
`LLM_ENABLED=false`에서는 규칙 기반 답변과 계산 기반 리포트를 사용합니다.
`spending`의 수치 계산 자체는 모델을 호출하지 않습니다.
에이전트는 송금·충전·계좌 변경을 실행하지 않습니다.

## Python과 웹의 경계

Python 패키지는 백엔드가 가져오고, `chatbot/index.ts`·`spending/index.ts`는 웹에서 공유합니다.
Vite와 TypeScript의 `@agent/chatbot`, `@agent/spending` 경로는 [frontend](../frontend/README.md)에서 설정합니다.
대화 UI는 [frontend/src/features/chatbot](../frontend/src/features/chatbot/README.md)에 있습니다.

## 검사

가상환경 활성화·의존성 설치 후 **저장소 루트**에서 실행합니다.

```bash
python -m pytest agent/spending/tests agent/chatbot/tests tests/chatbot tests/reports
python -m mypy backend agent mcp
```

공유 TypeScript·React 코드는 프론트엔드 의존성을 설치한 후 검사합니다.

```bash
cd frontend
npm test
npm run lint
npm run build
```
