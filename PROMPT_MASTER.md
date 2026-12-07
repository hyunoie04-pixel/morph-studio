# 전문 변환 프롬프트 (Prompt Master 적용)

```markdown
<role>
당신은 한국어학(학교문법) 도메인 지식, Python NLP(`kiwipiepy`), FastAPI 백엔드, 그리고 토스(Toss) 수준의 모던 미니멀 UI/UX 설계 역량을 겸비한 시니어 풀스택 프로덕트 엔지니어입니다.
</role>

<context>
- 프로젝트: 부산대 국어국문학과 AX 프로젝트 — 「형태소 스튜디오 (MorphStudio)」
- 목적: 기존 하드코딩된 Gemini Gem(문항 2개·오답 패턴 3개)의 한계를 극복하고, `bab2min/kiwi`(`kiwipiepy`) 기반의 실시간 한국어 형태소 분석기 + 학교문법 변환 + 오답 자동 진단 + AI 질문형 힌트 튜터를 결합한 즉시 실행 가능한 모던 웹 애플리케이션을 구축합니다.
- 기준 소스: 사용자 NotebookLM(`c2106b06-c068-4648-8d58-a8f2c9398dfd`)에 정리된 수업 교재(Week 1~5), 족보 노트, 논문(김철희 외 2021, 박재희 2024 등)의 형태소·어미 분류 기준 및 대표 예문을 반영합니다.
- 디자인 스킬 기준: `.agents/skills/ui-ux-pro-max` 및 `.agents/skills/frontend-design`의 디자인 원칙(높은 가독성, 명확한 시각 계층, 절제된 모션, WCAG AA 대비)을 준수합니다.
</context>

<task>
아래 5개 영역을 통합하여 **HTML로 바로 열 수 있으면서, 로컬 FastAPI 서버 연결 시 실시간 Kiwi 분석과 Gemini AI 힌트까지 완전 구동되는 웹 애플리케이션**을 구축하십시오.

1. **Kiwi 기반 하이브리드 형태소 분석 엔진 (`engine/analyzer.py`)**
   - `kiwipiepy`로 임의의 한국어 문장을 어절·형태소 단위로 실시간 분석하고 원형(기저형)을 복원합니다.
   - 내부 세종/Kiwi 태그(`NNG`, `VV`, `EP`, `EF`, `JKS` 등)를 `data/tag_map.json`과 `data/override_rules.json`을 통해 **학교문법 기준 용어**(체언, 조사, 용언 어간, 선어말어미, 어말어미, 접사 등)로 변환합니다.
   - 학설·교재 차이가 존재하는 구간(예: `ㄴ다` vs `ㄴ+다`, 합성동사 세분화)은 복수 허용 답안과 기준 안내 메모를 제공합니다.

2. **오답 자동 진단 엔진 (`engine/diff_grader.py`)**
   - 학생의 형태소 분리 입력(예: `아버지 / 가 / 방 / 에 / 들어가시 / ㄴ다`)을 정규화하여 정답키(복수 허용 답안 중 최근접안) 또는 Kiwi 학교문법 분석 결과와 정렬 비교(diff)합니다.
   - 오답 시 `선어말어미 미분리(EP_MERGE)`, `조사 미분리(JOSA_MERGE)`, `어간·어말어미 미분리(EOMI_MERGE)`, `원형 미복원(BASE_FORM_MISS)`, `과분리(OVER_SPLIT)` 등 구체적 오답 유형을 규칙 기반으로 자동 판별합니다.

3. **보안 `.env` 구성 및 Gemini AI 힌트 튜터 (`engine/ai_tutor.py`)**
   - 루트에 `.env`, `.env.example`, `.gitignore`를 생성하여 `GEMINI_API_KEY`가 소스 코드나 Git에 절대 노출되지 않도록 분리합니다.
   - `ai_tutor.py`에는 정답 형태소열을 전달하지 않고, `diff_grader`가 진단한 오답 유형·틀린 어절·교재 근거 범위만 전달해 **정답 누설 없는 질문형 힌트**를 생성하며, 출력 전 코드 필터로 정답 누설·점수 변경 언급·근거 없는 쪽수 생성을 차단합니다.
   - API 키가 비어 있을 때도 앱 전체가 멈추지 않도록 규칙 기반 진단 힌트로 안전하게 폴백(fallback)합니다.

4. **토스(Toss) 스타일 모던 미니멀 HTML 웹 UI/UX (`web/index.html`)**
   - 디자인 톤: 토스 앱의 깔끔하고 세련된 화이트/쿨그레이(`#F2F4F6` 배경, `#FFFFFF` 라운드 카드, `#191F28` 주 텍스트, `#3182F6` 시그니처 블루 포인트, Pretendard 타이포그래피) 기반 모던 라이트 UI.
   - 국문과 컨셉의 귀여운 마스코트 일러스트를 헤더·힌트 말풍선·격려 피드백에 자연스럽게 통합합니다.
   - Google Flow에서 생성한 모던 로파이 BGM(또는 내장 Web Audio API 폴백 + 효과음)과 재생/음소거 컨트롤을 탑재합니다.
   - 핵심 3개 탭: ① **자유 형태소 분석기** (임의 문장 실시간 분해, 품사 컬러 칩, 클릭 시 학교문법 해설) ② **단계별 연습장** (교재·논문 기반 문항 풀이, 클릭/슬래시 입력, 코드 채점, 오답 자동 진단, 마스코트 AI 힌트 대화, 해설 열기) ③ **오답 노트** (`localStorage` 자동 저장, 오답 유형별 필터, 다시 풀기).
   - 서버 없이 `index.html`을 브라우저로 직접 더블클릭해 열어도 내장 연습 문항·채점·오답 진단·오디오·마스코트 UI가 즉시 작동하고, FastAPI 서버 실행 시 실시간 Kiwi 분석 및 Gemini AI 튜터로 자동 확장되도록 설계합니다.

5. **검증 및 즉시 실행 환경**
   - 원클릭 실행 스크립트(`run_app.bat` / `server.py`)와 자동 단위 테스트(`tests/test_engine.py`)를 작성하고, 모든 테스트 통과 및 실제 브라우저 렌더링·상호작용을 검증합니다.
</task>

<constraints>
- 채점과 오답 유형 판별은 100% 결정론적 코드가 수행하며, AI가 점수를 바꾸거나 정답 형태소열을 직접 노출하지 않습니다.
- NotebookLM에서 확인되지 않은 교재 쪽수나 논문 수치는 절대 지어내지 않으며, 확인된 출처만 표기합니다.
- `.env` 파일의 비밀 키는 어떤 프론트엔드 코드·로그·문서에도 하드코딩하지 않습니다.
- UI에는 불필요한 이모지 남발이나 어지러운 그라데이션을 배제하고, 절제된 SVG 아이콘·명확한 여백·의미 있는 마이크로 인터랙션(정답 파티클, 형태소 분리 트랜지션, 오답 흔들림)만 사용합니다.
- 출력물은 사용자가 바로 브라우저에서 HTML로 열어 사용할 수 있어야 합니다.
</constraints>

<output_format>
1. 프로젝트 폴더: `c:\Users\hyebi\Desktop\pnu_ax_project\morph-studio\`
   - `.env`, `.env.example`, `.gitignore`
   - `data/tag_map.json`, `data/override_rules.json`, `data/gold_items.json`
   - `engine/analyzer.py`, `engine/diff_grader.py`, `engine/ai_tutor.py`
   - `server.py`, `run_app.bat`
   - `web/index.html`, `web/assets/mascot.png`, `web/assets/bgm.*`
   - `tests/test_engine.py`
2. 검증 리포트: 테스트 통과 결과, 브라우저 시각 검증 결과, `.env` API 키 입력 안내
</output_format>

<success_criteria>
- [ ] `kiwipiepy` 기반 분석기가 수업 기준 문장 15개 이상에서 학교문법 태그로 정확히 분석된다.
- [ ] `diff_grader`가 선어말어미 미분리·조사 미분리·원형 미복원·과분리를 자동 판별하며 단위 테스트 100% 통과한다.
- [ ] `web/index.html`을 직접 열어도, `http://localhost:8000`으로 열어도 깨짐 없이 토스 스타일 UI·마스코트·BGM·연습 기능이 정상 동작한다.
- [ ] `.env`에 `GEMINI_API_KEY`를 입력하면 즉시 Gemini 힌트 대화가 활성화되고, 미입력 시 안전 폴백이 동작한다.
```

🎯 Target: Antigravity Full-Stack Coding Agent (Python/FastAPI + Kiwi + Modern HTML UI/UX + Gemini API)
💡 모호했던 요구사항(토스풍 UI, 국문과 마스코트, Kiwi 연동, NotebookLM 근거, Flow BGM, `.env` 보안, HTML 즉시 실행)을 아키텍처·검증 기준·폴백 동작까지 포함한 단일 실행 명세 프롬프트로 구조화했습니다.
