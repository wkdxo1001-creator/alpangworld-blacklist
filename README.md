# 알팡월드 블랙리스트

Flask + SQLite 기반의 1인 관리자 운영형 피해사례 제보/검토 사이트입니다.

## 로컬 실행
1. Python 3.11+ 설치
2. `pip install -r requirements.txt`
3. 환경변수 `SECRET_KEY`, `ADMIN_PASSWORD` 설정
4. `python app.py`
5. 브라우저에서 `http://localhost:5000`

## 최초 관리자 비밀번호
환경변수 `ADMIN_PASSWORD`가 최초 DB 생성 시 관리자 비밀번호가 됩니다.
배포 전 반드시 강한 비밀번호로 변경하세요.

## AdSense
승인 후 `templates/base.html`의 AdSense 주석 부분에 Google이 발급한 실제 publisher ID를 넣습니다.
AdSense 승인 전에는 광고 코드를 활성화하지 않는 것을 권장합니다.

## 운영상 주의
- 사용자 제보는 자동 공개되지 않고 pending 상태로 저장됩니다.
- 승인된 제보만 공개됩니다.
- 관리자 검토 전에는 광고를 표시하지 않는 구조입니다.
- 실제 서비스 전에는 개인정보처리방침을 실제 수집/보관 방식에 맞게 법률 검토 및 수정하세요.
- 도메인, 문의 이메일, 사업자/운영자 정보 등 실제 운영정보를 배포 전에 입력하세요.
