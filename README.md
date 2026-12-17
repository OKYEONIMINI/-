# 경남 뉴스보드 | 지역신문 일일 현황판 (자동 갱신 스타터 키트)

GitHub Actions로 최신 기사를 `data/news.json`에 누적 저장하고, Netlify에 연결해 자동 배포할 수 있는 정적 웹앱 패키지입니다.

## 포함 파일
- `index.html` — 한 줄 신문사 탭(`#press-pills`)과 전체 날짜·18개 시군·분야 필터가 포함된 단독 HTML (기본으로 `./data/news.json`을 불러오며, 로컬 `file://`로 열면 내장 검증 스냅샷 26건을 표시합니다.)
- `data/news.json` — 검증 완료된 초기 기사 아카이브 (8개 신문사, 26건)
- `scripts/fetch_news.py` — Python 3 표준 라이브러리 전용 수집·병합 스크립트 (별도 `pip install` 불필요)
- `.github/workflows/update-news.yml` — 30분 간격(`*/30 * * * *`) 자동 실행 및 수동 실행(`workflow_dispatch`) 워크플로

## 3단계 설정 가이드

### 1. GitHub 저장소 생성 및 파일 업로드
1. GitHub에서 새 저장소를 만듭니다.
2. 이 ZIP의 압축을 푼 뒤 내부 파일(`index.html`, `data/`, `scripts/`, `.github/`)을 저장소 루트에 업로드(푸시)합니다.
   - 숨김 폴더인 `.github/`이 빠지지 않도록 주의하세요.

### 2. Actions 탭에서 수동 실행 테스트
1. 저장소의 **Actions** 탭 → **Update Gyeongnam Newsboard** 선택
2. **Run workflow** 버튼을 눌러 수동 실행합니다.
3. 실행이 끝나면 새 기사가 있을 경우 `data/news.json`이 자동 커밋됩니다.

### 3. Netlify에서 GitHub 저장소 연결
1. Netlify → **Add new site** → **Import an existing project** → GitHub 저장소 선택
2. 빌드 설정: **Build command**는 비워 두고, **Publish directory**는 `.` (루트)로 설정 후 **Deploy**합니다.
3. 이후 `data/news.json`이 갱신될 때마다 Netlify가 자동으로 재배포합니다.

## 참고
- 일부 언론사는 RSS를 제공하지 않거나 자동화 요청을 차단할 수 있습니다. `scripts/fetch_news.py`는 실패한 피드를 자동으로 건너뛰고 기존 `data/news.json` 기록을 그대로 보존합니다.
- 상단 KPI와 날짜별 건수는 항상 실제로 로드된 기사 건수를 기준으로 계산됩니다.

## 수집 주기 조정 안내
- 기본 수집 주기는 **30분 간격**(`*/30 * * * *`)입니다.
- 특정 언론사에서 잦은 요청을 차단할 경우 `.github/workflows/update-news.yml`의 `cron` 값을 `"0 * * * *"` (1시간 간격)으로 변경해 사용하세요.
