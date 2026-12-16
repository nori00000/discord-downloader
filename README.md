# sociai 디스코드 보관함 / sociai Discord Vault

## 일반 사용자: 3단계로 시작

1. [최신 릴리스](https://github.com/nori00000/discord-downloader/releases/latest)에서 내 운영체제 파일을 받습니다. Windows x64는 `sociai-Discord-Vault-windows-x64.exe`, macOS Apple Silicon은 `sociai-Discord-Vault-macos-arm64.zip`, Intel Mac은 `sociai-Discord-Vault-macos-x64.zip`입니다.
2. Windows는 `.exe`를 더블클릭하고, Mac은 ZIP을 풀어 `sociai Discord Vault.app`을 엽니다. 처음 실행할 때 DCE가 자동으로 설치되므로 인터넷 연결이 필요합니다.
3. GUI의 **토큰 설정**을 눌러 Discord 토큰을 넣고 내보냅니다. 토큰은 **Discord 웹 브라우저**에서 개발자 도구(F12, Mac은 Cmd+Option+I) → Network → 채널 클릭 → `messages` 요청 → Headers의 `authorization` 값에서 얻을 수 있습니다. 데스크톱 앱에서는 이 안내를 따르지 마세요. 토큰을 다른 사람에게 보내지 마세요.

Mac에서 “확인되지 않은 개발자” 경고가 나오면 앱을 우클릭해 **열기**를 선택하세요.

앱 본문은 Pretendard가 설치되어 있으면 사용하고, 없으면 Apple SD Gothic Neo → Noto Sans KR → 시스템 기본 글꼴 순으로 표시합니다. 글꼴 파일은 실행 패키지에 묶지 않습니다.

가상 데이터로 촬영한 화면: [첫 화면](docs/screenshots/first-screen.png) · [정보(About)](docs/screenshots/about.png)

## 개발자 / Developer

만든 사람: [nori00000](https://github.com/nori00000) · 해커팜(Hacker Farm) · [sociai.org](https://sociai.org). 해커팜은 농장에서 AI·XR 체험 교육을 하는 곳입니다. 프로필에서 다른 공개 저장소도 둘러보세요. 이 도구가 도움이 됐다면 [저장소에 Star](https://github.com/nori00000/discord-downloader)를 부탁드립니다. 버그와 기능 요청은 [Issues](https://github.com/nori00000/discord-downloader/issues)에 남겨주세요.

Made by [nori00000](https://github.com/nori00000) · Hacker Farm · [sociai.org](https://sociai.org). Hacker Farm provides hands-on AI and XR education on a farm. Explore the developer's other public repositories on their profile. If this tool helped, please [Star the repository](https://github.com/nori00000/discord-downloader). Report bugs and request features in [Issues](https://github.com/nori00000/discord-downloader/issues).

> **한눈에 / At a glance**
>
> A cross-platform CLI/GUI wrapper around DiscordChatExporter.Cli for exporting Discord chat logs into local files.
>
> 한영 프로젝트 설명, 검색 키워드, 저작권 범위: [PROJECT.md](./PROJECT.md) · [NOTICE.md](./NOTICE.md) · [PUBLICATION_REVIEW.md](./PUBLICATION_REVIEW.md)


![CI](https://github.com/nori00000/discord-downloader/actions/workflows/test.yml/badge.svg)

[DiscordChatExporter.Cli](https://github.com/Tyrrrz/DiscordChatExporter)를 쉽게 사용하기 위한 크로스 플랫폼 CLI/GUI 래퍼 도구입니다.

## 주요 기능

- Discord 채널 URL 또는 채널 ID로 채팅 로그 내보내기
- 다양한 출력 형식: HTML, TXT, JSON, CSV, **Markdown (Obsidian 호환)**
- 날짜 범위 지정 내보내기 (단일 채널/서버/DM)
- 서버 전체(guild) / DM 전체 일괄 내보내기
- 사용자·봇 토큰 선택 및 운영체제 키체인 저장
- GUI: 채널 목록 조회 및 다중 채널 배치 내보내기
- GUI: 미디어 다운로드 후 아바타/이모지 자동 정리 옵션
- GUI (tkinter) / CLI 두 가지 인터페이스
- macOS (Apple Silicon) / Windows / Linux 지원

## 사전 요구사항

아래 소스 설치 방법에만 **Python 3.9 이상**과 [DiscordChatExporter.Cli](https://github.com/Tyrrrz/DiscordChatExporter/releases)가 필요합니다. 위의 실행 패키지는 Python 설치가 필요 없으며 DCE를 첫 실행 때 자동으로 준비합니다.

### DiscordChatExporter.Cli 다운로드

| OS | 다운로드 파일 |
|----|-------------|
| macOS (M1/M2/M3) | `DiscordChatExporter.Cli.osx-arm64.zip` |
| macOS (Intel) | `DiscordChatExporter.Cli.osx-x64.zip` |
| Windows (64-bit) | `DiscordChatExporter.Cli.win-x64.zip` |
| Windows (ARM) | `DiscordChatExporter.Cli.win-arm64.zip` |
| Linux (64-bit) | `DiscordChatExporter.Cli.linux-x64.zip` |

## 설치

### macOS

```bash
# 1. 저장소 클론 또는 소스 다운로드
cd ~/Documents/dev/discord-exporter

# 2. 패키지 설치 (editable 모드)
pip3 install -e .

# 3. DiscordChatExporter.Cli 다운로드 및 압축 해제
# ~/Downloads/DiscordChatExporter.Cli.osx-arm64/ 에 위치한다고 가정

# 4. 실행 권한 부여 (macOS에서 필요)
chmod +x ~/Downloads/DiscordChatExporter.Cli.osx-arm64/DiscordChatExporter.Cli
```

### Windows (PowerShell)

```powershell
# 1. 저장소 클론 또는 소스 다운로드
cd C:\Users\YourName\Documents\discord-exporter

# 2. 패키지 설치
pip install -e .

# 3. DiscordChatExporter.Cli 다운로드 및 압축 해제
# C:\Tools\DiscordChatExporter\ 에 위치한다고 가정
```

### pip를 통한 직접 설치

```bash
# macOS
pip3 install .

# Windows
pip install .
```

## 초기 설정

소스 설치에서는 처음 사용 시 Discord 토큰과 DCE 경로를 설정할 수 있습니다. 릴리스 실행 패키지에서는 DCE 경로가 자동 설정됩니다.

```bash
discord-exporter setup
```

또는 명령줄로 직접 설정:

```bash
# macOS
discord-exporter setup --dce-path ~/Downloads/DiscordChatExporter.Cli.osx-arm64/DiscordChatExporter.Cli

# Windows
discord-exporter setup --dce-path "C:\Tools\DiscordChatExporter\DiscordChatExporter.Cli.exe"
```

### 환경 변수로 설정 (선택사항)

```bash
# macOS (.zshrc 또는 .bashrc에 추가)
export DISCORD_TOKEN="your-token-here"
export DCE_PATH="$HOME/Downloads/DiscordChatExporter.Cli.osx-arm64/DiscordChatExporter.Cli"

# Linux (.zshrc 또는 .bashrc에 추가)
export DISCORD_TOKEN="your-token-here"
export DCE_PATH="$HOME/Downloads/DiscordChatExporter.Cli.linux-x64/DiscordChatExporter.Cli"

# Windows (PowerShell 프로필에 추가)
$env:DISCORD_TOKEN = "your-token-here"
$env:DCE_PATH = "C:\Tools\DiscordChatExporter\DiscordChatExporter.Cli.exe"
```

## Discord 토큰 얻기

1. Discord를 웹 브라우저에서 열고 개발자 도구 열기 (F12 또는 Cmd+Option+I)
2. Network 탭 선택
3. 아무 채널 클릭
4. `messages` 요청 찾기
5. Headers에서 `authorization` 값 복사

> **주의**: 토큰은 절대 타인과 공유하지 마세요. 이 도구는 토큰을 로컬에만 저장하며 외부로 전송하지 않습니다.

## GUI 사용법

GUI를 사용하면 명령어 없이 시각적으로 Discord 채팅을 내보낼 수 있습니다.
여러 채널을 선택해 실행하면 채널별 진행 수와 경과 시간이 표시됩니다. 중지하거나 일부 채널이 실패한 뒤 같은 설정으로 다시 실행하면 이미 완료된 파일은 건너뜁니다.

### GUI 실행

```bash
# 방법 1: 모듈로 실행
python -m discord_exporter.gui

# 방법 2: 엔트리포인트로 실행 (pip install 후)
discord-exporter-gui
```

### GUI 사용 절차

1. **초기 설정** (최초 1회)
   - 상태바에서 "토큰 설정" 클릭 → 사용자 또는 봇 토큰 선택 → 토큰 입력
   - DCE는 처음 실행할 때 자동으로 준비됩니다. 자동 준비에 실패할 때만 "찾아보기"로 파일을 선택합니다.

2. **내보내기 실행**
   - Discord 채널 URL을 상단 URL 필드에 붙여넣기 → 서버/채널/스레드 ID 자동 분석
   - 또는 서버 ID / 채널 ID / 스레드 ID 필드에 직접 입력
   - 출력 형식 선택 (HTML Dark 권장)
   - "내보내기 실행" 클릭

3. **완료**
   - 완료 다이얼로그에서 "폴더 열기" 클릭
   - 또는 상태바에 표시된 경로 확인

### GUI 자주 겪는 오류

| 오류 | 원인 | 해결 방법 |
|------|------|----------|
| "토큰이 설정되지 않았습니다" | 토큰 미입력 | 상태바 "토큰 설정" 클릭 → 토큰 입력 |
| "DCE 파일을 찾을 수 없습니다" | DCE 경로 잘못됨 | "찾아보기"로 DCE 파일 다시 선택 |
| "DCE 파일에 실행 권한이 없습니다" | macOS 권한 문제 | 터미널에서 `chmod +x /path/to/DCE` 실행 |
| "URL 오류" (내보내기 대상 표시란 인라인) | 잘못된 Discord URL 형식 | Discord에서 채널 URL 다시 복사 또는 채널 ID 직접 입력 |
| "시작일이 종료일보다 늦거나 같습니다" | 날짜 순서 오류 | 시작일을 종료일보다 이전으로 수정 |
| "폴더에 쓰기 권한이 없습니다" | 출력 폴더 권한 | 다른 폴더 선택 또는 권한 변경 |

### Discord 채널 URL 복사 방법

1. Discord 웹 또는 앱에서 원하는 채널 열기
2. 브라우저 주소창의 URL 복사 (웹)
3. 또는 채널 우클릭 → "링크 복사" (앱)

URL 형식: `https://discord.com/channels/서버ID/채널ID`

---

## CLI 사용법

### 봇 토큰 사용

서버에서 승인받은 봇을 초대한 뒤 Discord Developer Portal에서 발급한 봇 토큰을 등록합니다. GUI에서는 **토큰 설정 → 봇**을 선택합니다. CLI에서는 아래처럼 계정 종류를 저장하거나 명령마다 `--token-type bot`을 지정합니다. 토큰은 명령줄 인자로 넣지 않습니다.

```bash
discord-exporter accounts --add archivebot --token-type bot
discord-exporter accounts --use archivebot
discord-exporter export -c 123456789012345678 --format json
# 환경변수 DISCORD_TOKEN을 사용하는 한 번의 명령에서도 종류 선택 가능
discord-exporter export -c 123456789012345678 --token-type bot --format json
```

봇은 자신이 들어간 서버에서 읽기 권한이 있는 채널만 내보낼 수 있습니다. DM 내보내기는 사용자 계정 경로를 사용하세요. DCE 2.48.0에서 `--bot`은 호환용 옵션이며 토큰 종류는 DCE가 판별합니다. 선택한 종류는 계정 설정과 CLI 호출 계약에 보존됩니다.

### 단일 채널 내보내기

```bash
# URL로 내보내기
discord-exporter export --url "https://discord.com/channels/123456789/987654321" --format html

# 채널 ID로 내보내기
discord-exporter export --channel-id 987654321 --format txt

# 출력 디렉터리 지정
discord-exporter export --channel-id 987654321 --format html --output-dir ./exports

# 날짜 범위 지정
discord-exporter export --channel-id 987654321 --after "2024-01-01" --before "2024-12-31"

# 미디어(이미지, 첨부파일) 포함
discord-exporter export --channel-id 987654321 --format html --media
```

### 서버 전체 내보내기

```bash
# 서버 ID로 내보내기
discord-exporter exportguild --guild-id 123456789 --format html

# URL로 내보내기 (아무 채널 URL)
discord-exporter exportguild --url "https://discord.com/channels/123456789/987654321"
```

### 선택한 여러 채널 내보내기

```bash
discord-exporter export-batch -c 123456789012345678 -c 123456789012345679 --format md
```

한 채널이 실패해도 나머지를 계속 처리하며 `[현재/전체]` 진행을 표시합니다.

### 마지막 메시지 이후만 JSON으로 내보내기

```bash
discord-exporter export -c 123456789012345678 --since-last --output-dir ./exports
discord-exporter export-batch -c 123456789012345678 -c 123456789012345679 --since-last --output-dir ./exports
```

첫 실행은 전체 JSON을 저장하고, 다음 실행부터 채널별 마지막 메시지 ID 이후만 받습니다. 이 옵션은 JSON 형식으로 고정되며 결과 파일을 덮어쓰지 않습니다. stdout은 기계가 읽을 수 있는 한 줄의 JSON입니다. 필드, 종료 코드, 커서 위치와 DCE JSON 범위는 [CLI JSON 계약](docs/CLI_JSON_CONTRACT.md)을 참조하세요.

### Discord 채널 증분 수집

`collect`는 설정 파일의 채널을 마지막 메시지 ID 이후부터 읽고 signal-hub 공통 봉투 JSONL을 생성합니다. `collect.example.json`을 `~/.discord-exporter/collect.json`으로 복사하고 `channels`에 수집을 허용받은 서버·채널 ID를 넣으세요. 비밀 토큰 값은 이 파일에 넣지 않습니다.

```json
{
  "account": "archivebot",
  "token_type": "bot",
  "channels": [{"guild_id": "223456789012345678", "channel_id": "123456789012345678"}],
  "output_dir": "out",
  "raw_dir": "raw",
  "database": "data/collect.sqlite3"
}
```

```bash
discord-exporter collect --since-last --config ~/.discord-exporter/collect.json
```

상대 경로는 설정 파일의 폴더를 기준으로 합니다. 결과는 수집한 UTC 날짜별 `out/discord-YYYY-MM-DD.jsonl`이며 원본 DCE JSON은 `raw/`에 보존됩니다. 봉투는 `item_uid=discord:<채널ID>:<메시지ID>`, `channel_type=messenger`, `platform=discord`, 해시한 `author_ref`, 원문 위치 `raw_ref`와 나머지 공통 필드를 담습니다. 같은 메시지를 다시 받아도 JSONL에 중복 줄이 생기지 않습니다. 새 항목만 파일 끝에 추가하므로 파일별 완전한 줄 뒤의 바이트 오프셋에서 이어 읽을 수 있습니다. 노트북 예약 실행은 [systemd 사용자 타이머 예시](docs/collect-systemd.md)를 참조하세요.

### SQLite 증분 동기화

```bash
discord-exporter sync -c 123456789012345678 -c 123456789012345679
discord-exporter sync -c 123456789012345678 --account second
```

서버 채널과 DM 채널 ID를 함께 지정할 수 있습니다. 채널별 마지막 메시지 시각을 `~/.discord-exporter/sync.sqlite3`에 기록하고 다음 실행에서는 그 시각부터 다시 가져옵니다. 중복 메시지는 ID로 합치며, 내용은 로컬 SQLite와 FTS5 검색 색인에 저장됩니다.

### DM 전체 내보내기

```bash
discord-exporter exportdm --format json
```

### 목록 조회

```bash
# 접근 가능한 서버 목록
discord-exporter list-guilds

# 서버의 채널 목록
discord-exporter list-channels --guild-id 123456789

# DM 채널 목록
discord-exporter list-dm
```

## 출력 형식

| 형식 | 설명 | 파일 확장자 |
|-----|------|-----------|
| `html` | HTML Dark 테마 (기본값) | `.html` |
| `html-dark` | HTML Dark 테마 | `.html` |
| `html-light` | HTML Light 테마 | `.html` |
| `txt` | 일반 텍스트 | `.txt` |
| `json` | JSON 형식 | `.json` |
| `csv` | CSV 형식 | `.csv` |
| `md` / `markdown` | Markdown (Obsidian 호환) | `.md` |
| `obsidian` | `md`의 별칭 — Obsidian Vault에 바로 드롭 | `.md` |

Markdown 내보내기는 내부적으로 DCE의 JSON 익스포트를 돌린 뒤 이미지 임베드,
서버/채널 헤더, 날짜별 섹션, 반응(reaction) 각주를 포함한 Obsidian-friendly
구조로 변환합니다.

## 명령어 옵션

### export

| 옵션 | 설명 |
|-----|------|
| `--url` | Discord 채널 URL |
| `-c, --channel-id` | Discord 채널 ID |
| `-f, --format` | 출력 형식 (기본값: html) |
| `-o, --output-dir` | 출력 디렉터리 |
| `--after` | 이 날짜 이후 메시지만 (YYYY-MM-DD) |
| `--before` | 이 날짜 이전 메시지만 (YYYY-MM-DD) |
| `--media` | 미디어 파일 다운로드 |
| `--include-threads` | 스레드 포함 (none/active/all) |

### exportguild

| 옵션 | 설명 |
|-----|------|
| `--url` | Discord 서버 URL (아무 채널 URL) |
| `-g, --guild-id` | Discord 서버 ID |
| (export와 동일한 옵션들) | |

### exportdm

| 옵션 | 설명 |
|-----|------|
| (export와 동일한 옵션들, URL/ID 제외) | |

> **참고**: `--include-threads`는 DM 채널에 스레드가 없으므로 exportdm에서 전달해도 무시됩니다.

## 설정 파일 위치

- **macOS/Linux**: `~/.discord-exporter/`
- **Windows**: `C:\Users\YourName\.discord-exporter\`

설정 파일:
- `config.json` - 계정 이름과 DCE 경로 등 비밀이 아닌 설정
- `.env` - 기존 경로 설정과의 호환용 파일 (새 토큰은 기록하지 않음)

토큰은 macOS 키체인 또는 Windows 자격 증명 관리자에 저장합니다. 기존 설정 파일에 토큰이 있다면 키체인이 사용 가능할 때 옮기고 원래 파일에서 제거합니다. CLI에서는 `discord-exporter accounts --add NAME --token-type user|bot`으로 계정을 추가하고 `discord-exporter accounts --use NAME`으로 전환합니다. 기존 계정은 사용자 토큰으로 간주합니다.

## 출력 파일명

기본 파일명 형식: `<서버>/<분류>/<채널명> [채널ID].<확장자>` (DCE의 `%G/%T/%C [%c]` 패턴)

같은 이름의 파일이 있으면 `(2)` 같은 접미사를 붙여 기존 파일을 보존합니다.

서버 전체(`exportguild`) 내보내기 시에는 `guild-<서버ID>-<YYYYMMDD-HHMMSS>/` 하위 디렉터리가 생성되고, 그 안에 채널별 파일이 저장됩니다.

DM 전체(`exportdm`) 내보내기 시에는 `dm-export-<YYYYMMDD-HHMMSS>/` 하위 디렉터리가 생성됩니다.

## 문제 해결

### macOS에서 "개발자를 확인할 수 없음" 오류

```bash
# DiscordChatExporter.Cli가 있는 디렉터리에서
xattr -d com.apple.quarantine DiscordChatExporter.Cli
```

### DCE를 찾을 수 없음

```bash
# DCE 경로 재설정
discord-exporter setup --dce-path /path/to/DiscordChatExporter.Cli
```

### 토큰 재설정

```bash
discord-exporter setup
# "토큰을 변경하시겠습니까?" 에서 y 입력
```

## 보안

토큰 처리는 가능한 한 보수적으로 설계되어 있습니다:

- **운영체제 키체인 저장.** 새 토큰은 설정 파일에 기록하지 않습니다. 첫 실행 때 DCE 파일을 받기 위해 GitHub에 연결하며, 이 요청에는
  Discord 토큰을 보내지 않습니다. Discord 내보내기 요청은 DCE가 처리합니다.
- **`chmod 0600` 자동 적용.** 설정 파일은 저장 즉시 소유자만 읽고 쓸 수 있게
  권한이 조여지며, 이전 버전에서 만들어진 world-readable 파일은 `ConfigManager`
  생성 시점에 자동으로 마이그레이션됩니다. (Windows에서는 POSIX 퍼미션 대신
  사용자 프로필 디렉토리의 ACL에 의존합니다.)
- **에러/로그 마스킹.** 모든 서브프로세스 출력은 `utils.sanitize_error_message`를
  통과해 Discord 토큰 패턴(`<TOKEN>`)으로 치환된 뒤에만 로그/예외에 기록됩니다.
  GUI의 상태바는 토큰 실값 대신 `✓ 설정됨` 상태 표시만 보여줍니다.
- **토큰 표시 규칙.** 대화형 입력은 `getpass` 사용, 설정 요약에는 `mask_token()`이
  적용한 `xxxx...xxxx` 형식만 노출됩니다.

의심스러운 노출이 있었다면 Discord 비밀번호를 변경해 기존 토큰을 무효화한 뒤
`discord-exporter setup`으로 새 토큰을 등록하는 것을 권장합니다.

## 개발 / 테스트

```bash
# dev 의존성과 함께 editable 설치
pip install -e ".[dev]"

# 린트
ruff check discord_exporter/ tests/

# 테스트
pytest
```

CI는 Linux + macOS 매트릭스(Py 3.9 – 3.13)와 Windows smoke 잡으로 구성되어
있습니다 — `.github/workflows/test.yml` 참고.

## 라이선스

MIT License

## 참고

- [DiscordChatExporter](https://github.com/Tyrrrz/DiscordChatExporter) - 실제 내보내기를 수행하는 도구
