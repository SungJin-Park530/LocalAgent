# Local Agent: 로컬 LLM 기반 작업 에이전트

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-TypeScript-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![Ollama](https://img.shields.io/badge/Ollama-Local_LLM-000000?logo=ollama&logoColor=white)](https://ollama.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Orchestration-1C3C3C)](https://langchain-ai.github.io/langgraph/)
[![SQLite](https://img.shields.io/badge/SQLite-Checkpoints-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)

Ollama 로컬 모델과 LangGraph를 기반으로 시스템 대시보드, 일반 대화 비서, 코딩 워크스페이스와 이미지 스튜디오를 제공하는 로컬 웹 애플리케이션입니다. FastAPI 백엔드와 React(TypeScript) 프론트엔드로 분리된 아키텍처 위에서 동작하며, 일반 대화는 CPU 임베딩 라우터가 의도를 분류하고 코딩 모드는 지정한 프로젝트 폴더 안에서 코드를 탐색·분석·수정합니다.

메인 모델 추론과 파일 처리는 모두 로컬 환경에서 수행됩니다. 시맨틱 라우터는 최초 실행 시 임베딩 모델을 내려받을 수 있으며, 웹·쇼핑 검색과 날씨 조회에는 네트워크 연결이 필요합니다.

> **참고**: 본 프로젝트는 초기 경량 프로토타이핑을 위해 **Streamlit** 단일 구조로 출발했으나, 워크스페이스 분할 뷰·코드 Diff·실시간 스트리밍 제어를 고도화하기 위해 **FastAPI + React/TypeScript** 구조로 전환되었습니다. (기존 Streamlit UI 코드는 `legacy/` 디렉터리에 보존되어 있습니다.)

## 누가 개발했나요?

<table>
  <tr>
    <td><a href="https://sungjin-park530.github.io/web_portfolio/"><img src="https://res.cloudinary.com/vrp8ghjs/image/upload/v1795673336/doc.png"></a></td>
    <td>저 '박성진'이 기획부터 개발까지 모두 담당했습니다. </br> 좌측 이미지를 클릭하시면 <b>포트폴리오 페이지</b>로 이동합니다! </td>
  </tr>
</table>

### 목차

Local Agent<br>
├── [빠른 사용](#quick-usage)<br>
├── [주요 특징](#key-features)<br>
├── [기술 스택](#tech-stack)<br>
├── [시스템 아키텍처](#architecture)<br>
├── [핵심 디렉터리](#core-directories)<br>
├── [기능 안내](#feature-guide)<br>
│   ├── [시스템 대시보드](#system-dashboard)<br>
│   ├── [대화와 도구](#chat-tools)<br>
│   ├── [코딩 워크스페이스](#coding-workspace)<br>
│   ├── [이미지 스튜디오](#image-studio)<br>
│   └── [대화 컨텍스트 관리](#conversation-context)<br>
├── [설치 및 실행](#setup-run)<br>
├── [테스트 및 빌드](#testing)<br>
└── [로컬 데이터와 네트워크](#local-data)

---

<a id="quick-usage"></a>
## 빠른 사용

백엔드 API 서버와 프론트엔드 개발 서버를 각각 실행한 뒤 브라우저에서 `http://localhost:5173`으로 접속합니다.

```powershell
# 1. 백엔드 실행 (가상환경 활성화 상태)
uvicorn backend.main:app --reload --port 8000

# 2. 프론트엔드 실행 (새 터미널)
cd frontend
npm run dev
```

- **시스템 대시보드**: 좌측 내비게이션 최상단에서 CPU·메모리·GPU/VRAM·디스크·네트워크 상태를 확인하고 Ollama/ComfyUI 서버 및 VRAM을 제어합니다.
- **일반 채팅 모드 (`Chat`)**
  1. 좌측 내비게이션 레일에서 **Chat**을 선택하고 상단 시스템 인디케이터로 서버 상태를 확인합니다.
  2. 채팅방을 생성한 뒤 페르소나와 활성화할 도구 그룹(`files`, `browser`, `web`)을 지정합니다.
  3. 작업을 지시하고 마크다운으로 정리된 결과 보고를 받습니다.
- **코딩 워크스페이스 (`Code`)**
  1. 좌측 내비게이션 레일에서 **Code**를 선택합니다.
  2. 워크스페이스 설정 팝오버(`⚙️`)에서 로컬 프로젝트 폴더, 코더 모델, 워크플로우(`Plan → Act` 또는 `Act`)를 지정합니다.
  3. **Plan → Act**는 수립된 계획을 검토·승인한 뒤 수정이 실행되며, **Act**는 즉시 탐색과 수정을 수행합니다.
  4. 중앙 타임라인과 우측 분할 **코드/Diff 뷰어**에서 변경 내역을 검토하고 필요 시 `Undo`로 되돌립니다.
- **이미지 스튜디오**: ComfyUI 연결을 설정하고 긍정·부정 프롬프트와 프리셋을 사용해 이미지를 생성합니다.

---

<a id="key-features"></a>
## 주요 특징

- **프론트-백 분리 아키텍처**: FastAPI(REST + SSE 스트리밍)와 React + TypeScript(Tailwind CSS)로 UI와 에이전트 코어를 완전히 분리했습니다.
- **시스템 대시보드**: 1초 간격 SSE 하드웨어 지표, 반응형 2열 보기, 통합 상태 인디케이터와 Ollama/ComfyUI 서버 및 VRAM 제어를 제공합니다.
- **공통 대화 인터페이스**: 메시지 복사·재시도·평가와 추가 메뉴를 제공하며 피드백을 SQLite에 저장합니다.
- **이미지 스튜디오**: ComfyUI 기반 이미지 생성과 사용자·기본 프롬프트 분리, SQLite 프롬프트 프리셋을 지원합니다.
- **CPU 시맨틱 라우팅**: `jinaai/jina-embeddings-v3` 임베딩과 앵커 문장 매칭으로 요청 의도를 분류해 GPU VRAM의 메인 모델을 교체하지 않습니다.
- **도구 사전 점검 & Smart Pass**: 비활성화된 도구가 필요한 요청은 `preflight_node`가 모델 호출 전에 먼저 안내하며, 작업 단서가 충분하면 되묻지 않고 즉시 도구를 실행합니다.
- **샌드박스 코딩 에이전트**: 지정된 워크스페이스 경로 바깥 접근을 차단(`Path Jail`)하고, Python 저장 전/후 AST 구문 검증, 빈손 종료(Zero-Write) 방지 가드, 턴 단위 스냅샷 `Undo` 및 라인별 `Diff` 비교를 제공합니다.

### 시스템 모니터링 API

- `GET /api/system/metrics`: 현재 자원 표본을 반환합니다. `GET /api/system/metrics/stream`은 연결별로 1초마다 같은 형식의 SSE `data`를 보냅니다.
- 메모리와 VRAM의 `gb`는 GiB(1024³바이트), 디스크 속도의 `mb_s`는 MiB/s, 네트워크의 `kbps`는 1000비트/s입니다. 속도는 첫 표본에서 0이며, 디스크 카운터를 드라이브에 대응할 수 없으면 해당 속도는 `null`입니다. NVIDIA GPU 또는 개별 지표를 사용할 수 없으면 `null`입니다.
- `GET /api/system/ai-runtime`: Ollama와 ComfyUI 상태를 반환합니다. 서버 또는 상세 조회를 사용할 수 없는 경우 관련 모델 목록이나 시스템 정보는 `null`입니다.
- `POST /api/system/ollama/models/load` 및 `/api/system/ollama/models/unload`: `{"model": "모델명"}`으로 모델을 무기한 유지하며 로드하거나 즉시 언로드합니다. `POST /api/system/comfyui/vram/unload`는 ComfyUI 모델과 캐시를 해제합니다.

### 루빅스 큐브 API

- `POST /api/cube/scramble`: `depth`(기본 8, 1~25)로 섞은 `state`와 `scramble_moves`를 반환합니다.
- `POST /api/cube/apply-moves`: `state`와 `moves`를 적용하고 새 상태와 `is_solved`를 반환합니다. 기본 면, 와이드(`r`), 슬라이스(`M`) 및 전체 회전(`x`)의 일반·역·180도 표기를 지원합니다.
- `POST /api/cube/solve`: `state`, 선택적 `max_nodes`(기본 30000, 최대 100000), `method`(`shortest` 기본값 또는 `cfop`), `orientation`(`yellow_top` 기본값, `white_top`, `color_neutral`)을 받아 해법과 각 수순 후의 `step_states`를 반환합니다. orientation 옵션은 CFOP에 적용되며, 응답에는 필요 시 정렬 수순이 포함됩니다. CFOP 응답은 `score`와 `Cross`, `F2L`, `OLL`, `PLL` 섹션을 포함합니다. 최단거리 풀이가 노드 제한 내 풀이에 실패하면 `solved`는 `false`입니다.
- `POST /api/cube/explain`: `state`, `moves`, 선택적 `question`을 활성 채팅방의 Ollama 모델에 전달해 `explanation`을 반환합니다. Ollama에 연결할 수 없거나 모델을 사용할 수 없으면 HTTP 503을 반환합니다.

상태는 U, R, F, D, L, B 면 순서의 54개 정수 배열이며 각 면은 바깥에서 본 행 우선 순서입니다. 색상은 순서대로 0~5이고 각 색상은 9개여야 하며, 센터 배열은 큐브 전체 회전으로 가능한 방향이어야 합니다. 이 검증은 그 밖의 물리적 도달 가능성을 보장하지 않습니다. 회전은 `R`, `R'`, `R2`처럼 표기합니다. 학습된 휴리스틱을 사용하는 가중치 A*는 최단 해법이나 제한 내 성공을 보장하지 않습니다.

CFOP 풀이를 사용하려면 별도 `rubiks-ml-solver` 워크스페이스의 `cfop/solver.py`와 관련 CFOP 파일이 import 가능하도록 `RUBIKS_ML_SOLVER_PATH`를 해당 워크스페이스 루트로 설정해야 합니다. 패키지를 찾을 수 없으면 `method: "cfop"` 요청은 HTTP 503을 반환합니다.

신뢰할 수 있는 `rubiks-ml-solver/artifacts/value_net_mvp.pt`를 `backend/artifacts/cube/value_net_mvp.pt`에 배치해야 합니다. PyTorch에서 CUDA를 사용할 수 있으면 풀이 중 GPU를 사용하고, 끝나면 가중치를 CPU로 반환합니다. GPU용 PyTorch 설치는 환경에 맞는 공식 배포판을 사용하세요. 체크포인트가 없으면 미완성 상태의 풀이 요청은 HTTP 503을 반환합니다.

---

<a id="tech-stack"></a>
## 기술 스택

| 구분 | 기술 |
|---|---|
| **Backend & API** | Python 3.10+, FastAPI, Uvicorn, Server-Sent Events (SSE) |
| **Frontend UI** | React, TypeScript, Vite, Tailwind CSS, `react-markdown` |
| **Agent Orchestration** | LangGraph, LangChain Core, `langchain-ollama`, Ollama |
| **Semantic Routing** | Sentence Transformers, `jinaai/jina-embeddings-v3` (CPU) |
| **Monitoring** | psutil, NVIDIA NVML (`nvidia-ml-py`) |
| **Data & Persistence** | SQLite (WAL 앱 상태 저장소 및 별도 LangGraph Checkpointer), HTTPX, Beautiful Soup |

*(참고: 초기 프로토타입 UI 프레임워크였던 `streamlit`은 본 코어에서 제거되었으며, 관련 레거시 코드는 `legacy/`에 보관되어 있습니다.)*

---

<a id="architecture"></a>
## 시스템 아키텍처

```mermaid
flowchart TB
    FE[frontend/<br/>React + TypeScript UI] <-->|REST API & SSE| BE[backend/<br/>FastAPI 서버 & 런타임]
    BE --> MODE{모드 라우팅}
    MODE --> ENG[engine.py<br/>일반 대화 LangGraph]
    MODE --> CENG[coding_engine.py<br/>코딩 모드 LangGraph]
    MODE --> SYS[시스템 지표 · 서버 · VRAM]
    MODE --> IMG[이미지 스튜디오 · ComfyUI]
    BE --> STATE[(data/app_state.db<br/>SQLite WAL 앱 상태)]

    ENG --> ROUTER[router_semantic.py<br/>CPU 임베딩 라우터]
    ROUTER --> EMBED[jinaai/jina-embeddings-v3]
    ENG --> PREFLIGHT{도구 활성 여부}
    PREFLIGHT -->|비활성| NOTICE[preflight_node 안내]
    PREFLIGHT -->|사용 가능| MAIN[Ollama 메인 모델]
    MAIN --> TOOLS[방별 도구: files / browser / web / 시간·날씨]
    ENG --> CHECKPOINT[(data/chat_checkpoints.db)]

    CENG --> CREAD[프로젝트 탐색 도구: 트리·레포맵·검색]
    CENG --> CWRITE[Act 단계 수정 도구 + AST 가드]
    CWRITE --> SNAP[WorkspaceSnapshotManager<br/>스냅샷 · Diff · Undo]
```

---

<a id="core-directories"></a>
## 핵심 디렉터리

```text
LocalAgent/
├── backend/                  # API, 시스템 모니터링, VRAM 및 SQLite 상태 저장소
├── frontend/                 # React + TypeScript 웹 클라이언트 (Vite + Tailwind)
├── engine.py                 # 일반 대화 LangGraph 엔진
├── coding_engine.py          # 코딩 워크스페이스 LangGraph 엔진
├── router_semantic.py        # CPU 임베딩 기반 의도 분류 라우터
├── room_manager.py           # 채팅방 영속성 관리
├── coding_manager.py         # 코딩 프로젝트 및 작업 태스크 영속성 관리
├── tools/                    # 일반 대화 도구 및 샌드박스 코딩 워크스페이스 도구
├── prompts/                  # 페르소나·도구·워크플로·코딩 프롬프트 지침
├── config/                   # 모델 프로필 및 시맨틱 라우터 앵커 설정
├── utils/                    # Ollama 헬스체크 등 공통 유틸리티
├── tests/                    # chat/, coding/, backend/{core,cube,image,lora,vram}/
├── legacy/                   # 초기 Streamlit UI 보존 디렉터리
└── requirements.txt          # Python 런타임 및 테스트 의존성 명세
```

*(세부 유틸리티 파일이나 로컬 전용 런타임 데이터 폴더는 트리를 간결하게 유지하기 위해 생략했습니다.)*

---

<a id="feature-guide"></a>
## 기능 안내

<a id="system-dashboard"></a>
### 시스템 대시보드
- **실시간 지표**: 사이드바 최상단 모드에서 CPU, RAM, GPU/VRAM, 디스크와 네트워크를 확인합니다. 1초 주기 SSE 스트림과 2열 반응형 보기 토글을 제공합니다.
- **통합 상태 및 서버 제어**: 상단 인디케이터는 3단계 상태와 호버 툴팁을 표시합니다. Ollama와 ComfyUI를 제어하며 Windows Terminal(`wt.exe`) 탭 연동 및 포트 기반 종료를 지원합니다. 실행 중인 Ollama 모델을 수동 로드·언로드하고 ComfyUI VRAM을 해제할 수 있습니다.

<a id="chat-tools"></a>
### 대화와 도구
- **방별 페르소나 및 도구 격리**: 채팅방마다 페르소나와 도구 그룹(`01_files` 로컬 파일 탐색·읽기·쓰기·내보내기, `02_browser` Chrome 방문 기록 조회, `03_web` 다나와 상품 검색 및 DuckDuckGo 폴백, 시간·날씨 조회)을 개별 바인딩합니다.
- **Smart Pass & 웹 정제**: 경로·키워드 등 단서가 있으면 즉시 도구를 호출하고, 단서가 전혀 없을 때만 역질문합니다. 웹 검색은 `include_keywords` 우선 정렬과 `exclude_keywords` 필터링(모호한 경우 `[문맥확인필요]` 표기) 및 `fetch_page_details` 본문 추출을 지원합니다.
- **공통 메시지 액션**: 대화 인터페이스에서 복사, 재시도, 좋아요/싫어요와 추가 메뉴를 사용합니다. 피드백은 SQLite에 영속 저장됩니다.

<a id="coding-workspace"></a>
### 코딩 워크스페이스
- **프로젝트 & 태스크 영속성**: 로컬 폴더를 연결해 프로젝트별 작업 태스크를 생성·이름 변경·관리할 수 있으며, 대화 기록·미승인 계획·고정 파일·모델 설정은 `data/app_state.db`에 저장됩니다. (연결 해제는 실제 폴더를 삭제하지 않습니다.)
- **안전한 탐색 및 수정**:
  - **탐색**: 프로젝트 트리, Python 및 TS/JS 선언 요약(Repo Map), 줄 범위 읽기, 텍스트 검색을 제공하며 표준 의존성·빌드 산출물·바이너리 파일은 자동 제외합니다.
  - **수정 및 가드**: 지정된 워크스페이스 외부 경로 접근을 차단하고, 고유 블록 치환 또는 파일 생성·덮어쓰기를 수행합니다. `.py` 파일은 저장 전후 AST 구문 검증을 거치며, `Act` 단계에서 실제 파일 쓰기 없이 종료되는 환각을 방지합니다.
- **고정 파일(Pinned Files) & Diff/Undo**: 태스크별로 핵심 파일을 고정해 매 턴 최신 내용(파일당 최대 200줄 / 20,000자)을 컨텍스트에 주입합니다. 실시간 SSE 단계 타임라인, 실행 중단(`Cancel`), 우측 분할 뷰어의 코드 열람·직접 저장·라인별 `Diff` 비교 및 턴 단위 `Undo`를 지원합니다.
- **Plan → Act 인계**: 계획 승인 컨트롤을 하단 입력 바에 고정하고, 승인 시 계획 단계의 파일 컨텍스트를 실행 단계에 전달합니다. 계획·실행 모델이 다를 때 VRAM 전환을 수행합니다. `replace_in_file`은 유연한 블록 매칭을 지원하며, 도구 호출의 비이스케이프 JSON을 복구하는 파서를 사용합니다.

<a id="image-studio"></a>
### 이미지 스튜디오
- 긍정·부정 프롬프트에서 사용자 입력과 기본 프롬프트를 분리하고 기본 프롬프트 영역을 접거나 펼칠 수 있습니다. 긍정·부정 기본값을 함께 채우는 기능도 제공합니다.
- 프롬프트 프리셋을 SQLite에 저장하고 불러올 수 있습니다. ComfyUI 연결 및 이미지 생성 설정은 스튜디오에서 관리합니다.

<a id="conversation-context"></a>
### 대화 컨텍스트 관리
- 대화 메시지와 도구 호출의 문자 길이를 합산해 토큰 수를 추정(`문자 수 / 2.5`)하고, 설정된 임계치를 초과하면 오래된 대화를 현재 선택된 메인 모델로 요약(`prompts/context_summary.md` 기준)하여 최근 4개 메시지와 함께 유지합니다.

---

<a id="setup-run"></a>
## 설치 및 실행

### 요구 사항
- **Python**: 3.10 이상 (권장 3.12)
- **Node.js**: 20.19 이상 (권장 v24 LTS)
- **Ollama**: 로컬 설치 및 사용할 LLM 모델 사전 다운로드
- **네트워크**: 최초 시맨틱 라우터 임베딩 모델 다운로드 및 웹·날씨 도구 사용 시 필요

### 1. 백엔드 환경 설정
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item config/settings.py.example config/settings.py
```

- `config/settings.py`에서 `MODEL_PROFILES`와 코더 모델 후보를 로컬 Ollama에 설치된 모델명에 맞게 수정합니다.
  ```bash
  ollama pull gemma4:12b
  ```
- 사용할 프롬프트의 `.md.example`을 `.md`로 복사해 작성합니다. 코딩 프롬프트는 대응하는 `.md`가 없으면 `.md.example`로 폴백하지만, 다른 프롬프트에 대해서는 자동 대체를 전제하지 마세요.

### 2. 프론트엔드 환경 설정
```powershell
cd frontend
npm install
```

### 3. 애플리케이션 실행
```powershell
# 터미널 1: FastAPI 백엔드 (포트 8000)
uvicorn backend.main:app --reload --port 8000

# 터미널 2: Vite React 프론트엔드 (포트 5173)
cd frontend
npm run dev
```
채팅 요청의 토큰 추정치와 Ollama 종료 사유, `prompt_eval_count`, `eval_count`, 소요 시간을 확인하려면 백엔드를 `uvicorn backend.main:app --reload --port 8000 --log-level debug`로 실행합니다. 입력 토큰은 모델 토크나이저가 아닌 추정치이며 이전 응답의 실측값으로 보정하므로, 모델별 토큰 수와 컨텍스트 초과를 완전히 보장하지는 않습니다. 출력 예약은 프로필의 `num_predict`를 기준으로 하며, 시스템 프롬프트와 현재 메시지 자체가 예산보다 크면 요청을 중단합니다.
채팅의 방 작업공간은 장기기억과 문서를 독립적으로 저장하며, 에이전트와 사용자의 동시 수정은 버전 충돌로 감지합니다. 일반 채팅은 파일·웹·브라우저 등 범용 도구 대신 방 전용 기억·문서 편집 도구만 사용합니다. 명시적인 편집 요청은 문구 기반 의도 규칙으로 도구를 선택하며, 실제 호출과 내용은 모델이 결정합니다. 문서의 직전 내용은 `previous_content`로 저장되어 문서 탭에서 비교할 수 있습니다. API는 `GET /api/chat/rooms/{room_id}/workspace` 및 `PUT /api/chat/rooms/{room_id}/workspace/{memory|document}`이며, 저장 본문에는 `content`와 조회한 `expected_version`을 전달합니다.

도구 모드에서는 Chrome 기본 프로필 방문 기록, 쇼핑 상품, 파일을 검색합니다. 보조 채팅은 로컬 기본 모델로 조건과 결과를 안내하며 파일 작업은 실행하지 않습니다. 쇼핑 수집처가 인기·등록일을 제공하지 않으면 해당 정렬은 검색 결과 순서로 표시합니다. 파일 삭제는 확인 후 수동 API `POST /api/files/delete`에서만 수행하며, 영구 삭제는 되돌릴 수 없습니다. 도구 화면은 `frontend/src/components/tools/ToolsWorkspace.tsx`의 `TOOLS_REGISTRY`에 컴포넌트와 초기 필드를 등록해 확장합니다.
실행 후 브라우저에서 `http://localhost:5173`으로 접속합니다.

---

<a id="testing"></a>
## 테스트 및 빌드

테스트는 `tests/chat/`, `tests/coding/`과 `tests/backend/`의 `core`, `image`, `lora`, `vram` 도메인으로 나뉩니다. 외부 서비스 없이 실행하는 통합 회귀 테스트와 프론트엔드 프로덕션 빌드는 다음과 같습니다.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/chat tests/coding tests/backend -q
cd frontend
npm run build
```

---

<a id="local-data"></a>
## 로컬 데이터와 네트워크

- **영속 데이터 경로**:
  - 채팅방·메시지 피드백, 코딩 워크스페이스·태스크, 이미지 설정·프리셋 등 앱 상태: `data/app_state.db` (SQLite WAL)
  - LangGraph 대화 체크포인트: 별도 `data/chat_checkpoints.db`
  - 기존 `data/rooms.json` 및 `data/coding_sessions.json`은 최초 실행 시 트랜잭션으로 가져오며 원본을 보존합니다. JSON 오류가 있으면 가져오기를 중단하고 오류를 표시합니다. SQLite WAL 사용 중 백업은 SQLite 백업 기능을 사용하거나 프로그램 종료 후 DB와 WAL 파일을 함께 보관하세요.
  - 검색 캐시 및 내보내기 결과: `cache/search_cache.json`, `search_result/`
- **외부 통신**: 웹·쇼핑 검색은 다나와와 DuckDuckGo를, 날씨 조회는 `wttr.in`을 사용합니다.
- **공개 저장소 주의사항**: `data/`, `cache/`, `search_result/`, 실제 `.md` 프롬프트 및 `config/settings.py`는 로컬 전용 데이터이므로 공개 저장소에는 예시 템플릿(`.example`)만 포함합니다.