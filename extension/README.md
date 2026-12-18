# Discord 대화 보존 확장 시제품

확장은 본인 Discord 계정의 **화면 DOM**에서 대화를 읽습니다. Discord API·계정 토큰·비밀번호·쿠키에 접근하지 않습니다. 수집한 메시지와 첨부 파일은 sociai 서버에 올리고, 증거 HTML·PDF·해시·서명·ZIP은 서버가 만듭니다. 고객은 sociai 웹에서 완성본을 받습니다.

## sociai 연결 설정

확장 ID는 `mbnpgmelnkiihaggcfokoecpgdfffiom`으로 고정되어 있고 redirect URL은
`https://mbnpgmelnkiihaggcfokoecpgdfffiom.chromiumapp.org/connect`입니다.
`manifest.json`에는 공개키만 있으며 개인키는 저장소 밖의
`~/.config/sociai-extension/extension-key.pem`에 권한 600으로 보관합니다.
Web Store 등록 시 이 개인키와 확장 ID의 일치를 확인해야 합니다.

팝업의 **sociai 계정 연결**은 클릭한 경우에만 `chrome.identity.launchWebAuthFlow`를
시작합니다. 콜백 fragment의 `state`와 redirect URL을 확인하고 `access_token`을
`chrome.storage.session`에 1시간 동안만 보관합니다. 업로드 ID와 Idempotency-Key는
재시작 후 업로드를 이어 가도록 `chrome.storage.local`에 보관합니다. 401이나 만료 시
재연결이 필요합니다. 서명 검증 공개키는 `license.js`에 고정돼 있고 key ID는
`sociai-discord-2026-12-16`입니다. 이용권 대상 잠금과 사용은 `/uploads` 생성에서
서버가 원자적으로 처리합니다. 업로드 사용 가능 여부는 sociai 서버 기능 게이트가 정하며, 저장소 준비 전에는 `uploads_unavailable` 응답으로 이용권을 잠그지 않습니다.

## 본인 테스트 서버 시험 절차

1. Chrome `chrome://extensions`에서 개발자 모드를 켜고 **압축해제된 확장 프로그램 로드**로 `extension/`을 고릅니다.
2. 본인 Discord 계정의 본인 테스트 서버에 채널을 만들고 테스트 메시지·답장·수정·작은 첨부를 넣습니다. 실제 피해 자료는 시제품 시험에 쓰지 않습니다.
3. 채널을 열고 확장 아이콘을 누릅니다. 업로드 동의·자동 스크롤 위험을 읽고 KST 시작 날짜를 선택한 뒤 **보존 시작**을 누릅니다. **멈춤/재개**와 **현재까지 업로드**를 확인합니다. 상단에서 더 읽지 못하면 과거 메시지 로딩을 확인하라는 안내가 나오며 자동 완료되지 않습니다.
4. **실제 화면 선택자 체크:** 테스트 메시지 수가 0이 아닌지, 채널·메시지 ID, 작성자와 연속 메시지 작성자, 원본 시각과 KST, 답장·수정 표시, 첨부 원본이 결과에 들어오는지 확인합니다. 수집 중 다른 채널로 이동하면 오류로 멈춰야 합니다. Discord 화면 구조가 바뀌면 `selectors.js`의 선택자와 버전을 갱신합니다.
5. 완료 화면의 메시지 수·미수집 첨부 목록을 확인하고 **sociai에서 완성본 확인**을 엽니다. 끊기면 **업로드 다시 시도**를 눌러 같은 이용권과 업로드 ID에서 이어 보냅니다.

**현재 운영 서버 업로드는 저장소 준비 전까지 비활성입니다.** 실제 sociai 시험 서버에서 storage를 켜면 동일한 확장 흐름으로 검증할 수 있습니다. `npm ci && npm test`는 가상 Discord 페이지와 모의 sociai API로 실행하며 실제 계정에 접속하지 않습니다. `screenshots/`의 두 화면도 합성 데이터입니다.

## 구현 경계

고객용 설치 절차와 화면은 [INSTALL-KO.md](INSTALL-KO.md)를 참고하세요. `extension-v*` 태그를 공개하면 개발자 모드 설치 ZIP을 GitHub Release에 첨부합니다.

Discord DOM 선택자는 `selectors.js`에 모으고 `selector_version`을 완료 요청에 기록합니다. 화면에 없는 작성자 ID·시각은 `null`로 둡니다. 이모지 이미지·임베드·스티커·리액션·전달 메시지의 전체 표현은 아직 보존되지 않습니다. 메시지는 500개씩, 최대 10MiB로 나누며 조각과 첨부를 합쳐 이용권당 500MiB로 제한합니다. 화면에 표시된 이미지와 첨부를 직접 받아 원본 크기를 확인합니다. 원본에 접근할 수 없으면 `skipped_attachments`에 기록합니다. 전체 한도를 넘으면 업로드 객체를 만들거나 이용권을 잠그기 전에 미리 안내합니다. 재접속하면 서버 상태를 조회해 같은 SHA-256으로 이미 받은 조각·첨부를 건너뜁니다. `/complete`에는 `chunk_hashes`와 `attachment_hashes`를 보내고 서버 수신 목록과 대조합니다. API가 선택한 `server` 또는 `presigned` 모드를 한 인터페이스로 처리합니다. Presigned URL은 HTTPS이며 URL origin과 `upload_origin`이 정확히 같고 코드의 허용 origin 목록에 있을 때만 사용합니다. URL은 메모리에서만 쓰며 저장·출력하지 않습니다. 업로드 origin과 optional host permission은 sociai가 정한 저장소 endpoint에 맞춰 배포 전에 고정해야 합니다. 현재 목록은 비어 있으므로 presigned 전송은 fail closed입니다.

이전에 만든 로컬 묶음 구현(`bundle.js`, `zip.js`)은 서버 쪽 재사용 참고용으로만 남겨 두었습니다. 확장 팝업은 이를 로드하지 않습니다.
