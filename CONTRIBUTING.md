# 기여 안내 / Contributing

## 개발 환경 / Development setup

Python 3.9 이상에서 저장소를 클론한 뒤 개발 의존성을 설치하세요. Use Python 3.9 or newer, clone the repository, then install development dependencies:

```bash
python -m venv .venv
```

가상환경 활성화 / Activate it: macOS/Linux `source .venv/bin/activate`; Windows PowerShell `.venv\Scripts\Activate.ps1`.

```bash
python -m pip install -e ".[dev]"
```

## 검사 / Checks

변경 후 테스트와 린트를 실행하세요. Run tests and lint after changes:

```bash
pytest -ra
ruff check discord_exporter/ tests/
```

## Pull request

1. 저장소를 fork하고 작업 브랜치를 만듭니다. Fork the repository and create a branch.
2. 변경 후 위 검사를 실행하고 커밋해 자신의 fork에 push합니다. Run the checks, commit, and push to your fork.
3. `main` 대상 PR에 변경 목적·확인한 동작·검사 결과를 적습니다. Open a PR against `main` with the purpose, behavior checked, and test results.

토큰·내보낸 대화 파일은 커밋하지 마세요. Never commit tokens or exported chats.

버그나 기능 제안은 [Issues](https://github.com/nori00000/discord-downloader/issues)에 먼저 남겨도 됩니다. You can also start with an Issue.
