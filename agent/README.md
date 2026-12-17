# Agent 모듈

기능별 에이전트 코드는 이 폴더의 하위 모듈로 관리합니다.
현재 모듈은 다음과 같습니다.

- [chatbot](chatbot/README.md): Qwen3-4B가 허용된 도구를 선택해 본인 금융 데이터로 답하는 챗봇.
- [report](report/README.md): 전월 소비와 비교해 마이데이터 화면에 짧은 리포트를 작성하는 에이전트.
- [spending](spending/README.md): 소비 집계 분석과 마이데이터 대시보드.

금융 API와 인증·계좌·원장 처리는 기존 `backend/`에서 관리하고,
각 에이전트에 필요한 지식·처리 로직·화면·테스트는 해당 모듈에 모읍니다.

각 에이전트의 `SPEC`에 역할·실행 순서·`use_tool`을 정의하며 DB 조회 도구는
프로젝트 최상위 [`mcp/`](../mcp/README.md)에 모읍니다. [LLM 실행 안내](../docs/llm-development.md).
