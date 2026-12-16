# 증분 JSON CLI 계약 (schema_version 1)

`discord-exporter export --channel-id ID --since-last`와 `export-batch -c ID ... --since-last`는 비대화형 명령입니다. 토큰은 키체인 또는 `DISCORD_TOKEN` 환경변수로 제공하고, DCE가 없으면 고정된 버전을 자동으로 준비합니다. `--since-last`는 JSON 파일을 만들며 HTML·CSV·Markdown과 `--after`·`--before`를 함께 사용할 수 없습니다.

## 단일 채널

성공 시 stdout은 **한 줄의 UTF-8 JSON 객체**이고 종료 코드는 0입니다. 다른 진행 문장은 stdout에 섞이지 않습니다.

```json
{"schema_version":1,"channel_id":"123456789012345678","path":"/absolute/path/to/export.json","message_count":2,"previous_message_id":"123456789012345670","last_message_id":"123456789012345680"}
```

| 필드 | 의미 |
| --- | --- |
| `schema_version` | 이 CLI 결과 객체의 스키마 버전. 현재 정수 `1` |
| `channel_id` | 요청한 채널 ID 문자열 |
| `path` | 생성된 DCE JSON 파일의 절대 경로 문자열. 기존 파일은 덮어쓰지 않음 |
| `message_count` | 이번 파일의 `messages` 배열 길이. 새 메시지가 없으면 `0` |
| `previous_message_id` | 실행 전에 저장된 마지막 메시지 ID 문자열 또는 첫 실행의 `null` |
| `last_message_id` | 이번 파일을 검증한 뒤 저장한 최대 메시지 ID 문자열. 새 메시지가 없으면 이전 값 유지 |

실패 시 종료 코드는 1이고 진단은 stderr로 나옵니다. 성공 JSON 객체는 출력하지 않으며 커서는 움직이지 않습니다. 출력 파일을 소비한 뒤 다음 명령을 실행하세요. 소비에 실패했다면 기존 `path`의 파일을 다시 처리할 수 있습니다.

## 여러 채널

`export-batch --since-last`는 성공 채널을 `results` 배열에 같은 객체로 담고, 실패 채널은 `failed` 배열에 `{ "channel_id": "...", "error": "..." }`로 담습니다. stdout은 한 줄의 JSON 객체입니다. 하나라도 실패하면 종료 코드는 1이며 성공한 채널의 커서는 유지됩니다.

```json
{"schema_version":1,"results":[{"schema_version":1,"channel_id":"123456789012345678","path":"/absolute/path/to/export.json","message_count":0,"previous_message_id":null,"last_message_id":null}],"failed":[]}
```

## 파일과 커서

`path`의 파일은 고정된 **DiscordChatExporter.Cli 2.48.0의 원본 JSON 형식**입니다. 최상위 `channel` 객체와 `messages` 배열을 사용하며, 각 메시지의 `id`는 숫자 문자열입니다. `guild`, 작성자, 본문, 첨부 등 나머지 필드는 DCE 형식을 그대로 보존합니다. 이 프로젝트가 버전 관리하는 기계용 계약은 위의 stdout 객체(`schema_version: 1`)와 `channel.id`·`messages[].id` 검증 범위입니다. DCE 버전을 바꿀 때 파일 필드 차이를 별도 릴리스 노트에 기록합니다.

커서는 `~/.discord-exporter/export-cursors.sqlite3`에 **계정 이름·토큰 종류·채널 ID**별로 저장합니다. 첫 실행은 전체 JSON을 받고, 다음 실행은 저장된 마지막 메시지 ID를 DCE `--after`에 전달합니다. JSON 파싱 실패, 채널 ID 불일치 또는 잘못된 메시지 ID는 커서를 올리지 않습니다. 서버 전체 `exportguild`와 DM 전체 `exportdm`에는 `--since-last`를 제공하지 않습니다. 필요한 채널 ID를 `export-batch`에 명시하세요.

chatharvest 같은 호출자는 배포 버전을 고정하고 `schema_version`을 확인한 뒤 `path` 파일을 처리해야 합니다. 기존 `export`의 기본 출력은 HTML이며, `--since-last`를 추가한 경우에만 JSON 파일과 stdout 계약이 적용됩니다.
