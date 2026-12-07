# 형태소 스튜디오 (MorphStudio)

국어학 수강생과 학생을 위한 **한국어 형태소 분석기 · 오개념 진단 연습 웹앱**입니다.

- **라이브 웹 배포 (GitHub Pages)**: https://hyunoie04-pixel.github.io/morph-studio/

## 주요 기능
1. **자유 형태소 분석기**: `bab2min/kiwi(kiwipiepy)` 분석 엔진 + 학교문법 품사/어미 매핑 + 수업 Week4 선어말어미 결합 순서 감지
2. **단계별 연습장 (1~4단계, 16문항)**: 코드 기반 오답 자동 진단(`선어말어미 미분리`, `조사 미분리`, `원형 미복원`, `과분리`) + 마스코트('한이') 질문형 힌트(정답 누설 차단)
3. **기준 자료실 (NotebookLM MCP + Gemini File Search)**: 교재·논문 기준 문서를 업로드하고 Kiwi 분석 결과와 교차검증
4. **자동 오답 노트 & 집중 환경**: 브라우저 `localStorage` 자동 저장, 마크다운 내보내기, 집중용 Lo-Fi 영상 BGM

## 로컬 풀스택 실행 (실시간 Kiwi + Gemini AI + NotebookLM 연동)
```powershell
copy .env.example .env
# .env 파일의 GEMINI_API_KEY= 뒤에 키 입력
.\run_app.bat
```
브라우저에서 `http://127.0.0.1:8000`으로 자동 실행됩니다.
