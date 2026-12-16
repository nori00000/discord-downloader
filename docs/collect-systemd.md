# 노트북에서 예약 수집하기 (systemd 사용자 타이머)

이 예시는 **Linux 또는 systemd를 켠 WSL**의 사용자 세션에서 30분마다 `collect`를 실행합니다. macOS와 Windows에는 systemd가 없으므로 이 파일을 설치하지 않습니다. 노트북이 꺼져 있거나 절전 상태일 때는 수집하지 않고, 다시 사용자 세션이 실행되면 `Persistent=true`가 놓친 실행을 한 번 따라잡습니다.

1. [README의 collect 설정](../README.md#discord-채널-증분-수집)을 마치고, 해당 사용자로 `discord-exporter collect --config ~/.discord-exporter/collect.json`을 한 번 직접 실행해 토큰·DCE·출력 경로를 확인합니다. 비밀 토큰은 서비스 파일이나 명령줄에 적지 않습니다. 키체인이 사용자 세션에서 열려 있어야 합니다.
2. `~/.config/systemd/user/discord-collect.service`를 만들고 아래 **실제 절대 경로**를 자신의 노트북 경로로 바꿉니다.

```ini
[Unit]
Description=Discord channel envelope collection

[Service]
Type=oneshot
ExecStart=/home/YOU/discord-downloader/.venv/bin/discord-exporter collect --since-last --unattended --config /home/YOU/.discord-exporter/collect.json
WorkingDirectory=/home/YOU
NoNewPrivileges=true
```

3. `~/.config/systemd/user/discord-collect.timer`를 만듭니다.

```ini
[Unit]
Description=Collect configured Discord channels every 30 minutes

[Timer]
OnCalendar=*:0/30
Persistent=true
RandomizedDelaySec=2m
Unit=discord-collect.service

[Install]
WantedBy=timers.target
```

4. 직접 실행과 다음 예약 시간을 확인합니다.

```bash
systemctl --user daemon-reload
systemctl --user start discord-collect.service
systemctl --user enable --now discord-collect.timer
systemctl --user list-timers discord-collect.timer
journalctl --user -u discord-collect.service -n 30 --no-pager
```

사용자 세션에 키체인이 없으면 예약 실행이 실패할 수 있습니다. 이때 서비스 파일에 토큰을 넣지 말고, 사용하는 OS의 키체인 접근 방식을 먼저 확인하세요. `--unattended`는 고정 버전 DCE의 로컬 SHA-256 기록을 확인하고, 없거나 달라졌으면 다운로드 없이 실패합니다. 먼저 같은 사용자로 명령을 직접 실행해 DCE를 준비하세요. 수집 파일은 설정 파일 기준 `out/discord-YYYY-MM-DD.jsonl`이고, 원본 DCE JSON은 `raw/`에 남습니다. 두 위치 모두 개인 대화가 담길 수 있으므로 백업 범위를 정할 때 함께 다룹니다.

JSONL 파일은 **수집한 UTC 날짜**별로 나뉘고, 기존 완성 줄은 다시 쓰지 않습니다. 이어 읽는 소비자는 파일별 마지막 **완전한 줄 뒤의 바이트 오프셋**을 보관하고 새 줄만 처리하세요. 중복 수집은 `item_uid`로도 방어하세요. 파일을 삭제하거나 오프셋 기록을 잃으면 처음부터 읽고 `item_uid`로 중복을 걸러야 합니다.
