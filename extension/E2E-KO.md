# 서버 연동 E2E

`npm run test:server`는 실제 sociai 시험 서버를 사용하고, Discord 화면과 첨부 파일만 합성 픽스처로 대체합니다. 이 흐름은 가입, 관리자 화면에서 이용권 발급, 로그인한 손님의 연결 승인, 보존 수집, 서버 업로드, 묶음 생성과 다운로드, 첨부 원본 해시, `SHA256SUMS.txt`, Ed25519 서명을 확인합니다.

자동화 Chromium에서 `chrome.identity.launchWebAuthFlow`의 callback 가로채기가 안정적이지 않아, E2E에서는 그 한 단계만 우회합니다. 일반 브라우저 탭에서 실제 sociai 연결 승인 페이지를 열고, Playwright `page.route`가 서버의 승인 POST를 전달한 뒤 서버가 돌려준 `chromiumapp.org/connect` 302 `Location`을 받아 state와 fragment bearer를 검사합니다. 이 bearer는 테스트 전용 임시 확장 복사본의 service worker를 통해 `chrome.storage.session`에만 기록합니다. 원본 확장 코드에는 테스트 경로가 없으며, Release 패키징은 명시적인 파일 목록만 복사하므로 E2E 스크립트와 임시 worker는 Release ZIP에 포함되지 않아야 합니다.

이 자동 검사는 `chrome.identity.launchWebAuthFlow` 자체를 검증하지 않습니다. 해당 단계는 대표님 계정으로 실제 Chrome에서 별도 수동 실측하며, 그 확인 전에는 OAuth 연결 경로 전체를 실측 완료로 보고하지 않습니다.

로컬 실행에는 loopback `SOCIAI_BASE_URL`, 임시 시험용 Ed25519 공개키 경로 `DISCORD_E2E_SIGNING_PUBLIC_KEY_PATH`, 활성화된 server-mode 업로드 API와 로컬 디스크 저장소가 필요합니다. 실제 계정, 실제 Discord 대화, 운영 서명키는 사용하지 않습니다.
