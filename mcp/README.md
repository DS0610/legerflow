# 금융 데이터 도구

[프로젝트 안내](../README.md) · [에이전트 안내](../agent/README.md) · [API 안내](../backend/api/README.md)

`resources/`는 DB·FAQ 조회 구현, `tools/`는 에이전트가 사용하는 도구 함수입니다.
`contracts.py`가 입력을 검증하고 `tools/registry.py`가 에이전트별 권한을 제한합니다.
현재는 FastAPI 안에서 호출하는 로컬 도구 레지스트리이며, 별도 JSON-RPC/stdio/HTTP MCP 서버를 실행하지 않습니다.
외부 MCP SDK 의존성은 없으며 모델에 `inputSchema`와 도구 설명을 전달합니다.

```text
mcp/
├── resources/
│   ├── api.py            # @router.post, 입력 검증·인증·읽기 전용 트랜잭션
│   ├── mydata.py         # 본인 계좌·소비 DB 조회와 집계
│   ├── help.py           # 이용안내 조회
│   └── context.py        # 서버가 주입하는 사용자·DB 세션
├── tools/
│   ├── chatbot_tools.py  # 챗봇이 선택하는 함수
│   ├── report_tools.py   # 리포트 에이전트가 선택하는 함수
│   └── registry.py       # 도구 스키마 노출·허용 목록 검사·실행
└── contracts.py
```

`tools/` 함수는 필요한 `resources/` 함수를 호출합니다. 같은 조회 구현을 사용하는
`POST /api/v1/mcp/resources/query_mydata`, `/get_monthly_spending`,
`/get_category_savings`, `/search_help` API도 제공합니다. 모두 Bearer 인증이 필요하며
`/docs`에서 입력 스키마와 `operation_id`를 확인할 수 있습니다.
에이전트는 같은 프로세스의 함수를 호출하므로 내부 HTTP 왕복이나 토큰 전달이 필요하지 않습니다.

## 도구와 권한

| 함수                   | 동작                                              | 사용 에이전트 |
| ---------------------- | ------------------------------------------------- | ------------- |
| `query_mydata`         | 계좌·잔액·수입·소비·거래 조회                     | 챗봇          |
| `search_help`          | 프로젝트 이용안내 FAQ 조회                        | 챗봇          |
| `get_monthly_spending` | 선택 월·전월의 카테고리별 증감과 증가·감소 기여도 | 리포트        |
| `get_category_savings` | 관측 소비의 10·20% 감축 시 절약액과 줄인 뒤 소비  | 리포트        |

에이전트의 `SPEC.use_tool`만 모델에 노출합니다. 모델이 도구와 인자를 선택하면
`use_tool()`이 허용 목록과 입력 스키마를 다시 검사한 다음 함수를 실행합니다.
모델 출력이 권한을 추가할 수 없으며 임의 함수 이름·SQL·사용자 ID·계좌 ID를 받지 않습니다.
실제 사용자와 선택 계좌는 인증된 HTTP 요청의 `ToolContext`에 서버가 주입합니다.
계좌 선택·조회에서도 기존 소유권 검사를 적용합니다.

금융 도구는 읽기 전용 DB 스냅샷에서 실행하고 결과를 받은 후 롤백합니다.
모델은 DB 연결이나 자격 증명을 받지 않습니다. 리포트 도구는 가맹점명·거래 원문을 전달하지 않습니다.
절약 금액은 정수 원으로 계산하고 원 미만은 버립니다. 감축 비율별 값은 관측 소비에 대한
별개 가정이며 예산·목표 설정을 의미하지 않습니다. 증가 비중의 분모는 순증액이 아니라
증가한 카테고리들의 증액 합계입니다. 상세 규칙은 [리포트 안내](../agent/report/README.md)를 참고하세요.

금액과 비교 기준은 서버가 사실 문장으로 만듭니다. 모델은 이를 읽고 근거 토큰을 인용해
리포트를 구성합니다. 서버는 토큰을 실제 문장으로 치환하고, 알 수 없는 토큰·직접 생성한 숫자·
잘못된 줄 수는 거절합니다. 자유 서술의 의미를 완전히 검증하는 장치는 아니므로
합성 질문으로 문장 품질도 평가해야 합니다.

실행 설정과 검사는 [LLM 개발 안내](../docs/llm-development.md)를 참고하세요.

## 실행과 검사

이 폴더의 서버를 따로 시작하지 않습니다. [빠른 시작](../README.md#빠른-시작)에 따라 FastAPI를 실행하면
리소스 API도 등록됩니다. 가상환경 활성화 후 **저장소 루트**에서 검사합니다.

```bash
python -m pytest tests/chatbot/test_llm_agents.py tests/reports
python -m mypy backend agent mcp
```

도구 추가 시 `contracts.py`의 입력 계약, `resources/` 조회, `tools/` 함수와 레지스트리,
에이전트의 `SPEC.use_tool`을 함께 확인합니다. 임의 SQL·사용자 ID 입력을 허용하지 않고
인증 문맥·계좌 소유권과 허용 목록 거절 동작을 검사합니다.
