# Memex in Browser

[English](README.md)

Chrome에서 읽은 것을 기억하는 메모리입니다. 기록은 이 Mac 안에만 둡니다. 페이지 구석의 작은 고양이가 그 기록이 지금 필요할 때 알려 줍니다.

> **상태: 사전 알파.** 아직 설치할 수 있는 것이 없습니다. 지금 이 저장소에는 비전, 로드맵, 버전 관리 계획만 있습니다. 첫 코드는 [M1 소울](docs/ROADMAP.md#m1-soul--010)과 함께 올라옵니다.

## 하려는 일

- **뜻으로 다시 찾기:** 모든 Chrome 프로필에서 본 페이지를 한국어와 영어로 찾습니다.
- **나에 대한 위키:** 오래 읽은 페이지를 주제별로 정리합니다. 모든 문장에 원본 링크가 붙습니다.
- **YouTube 피드 기록:** 무엇이 떴는지, 무엇을 눌렀는지, 무엇을 직접 찾아 봤는지 기록합니다. 일주일이 쌓이면 대시보드에서 비교합니다.
- **근거가 있을 때만 말하기:** "이 페이지는 5일 전 '업무' 프로필에서 12분 읽었어요." 같은 말만 합니다. 칭찬, 팁, 잡담은 하지 않습니다.

페이지 글 외에도 클릭, 페이지의 어느 부분이 얼마나 화면에 보였는지, 본 이미지, 페이지 종류와 가격 같은 페이지 특성을 기록합니다. 입력한 글, 마우스 움직임, 화면은 기록하지 않습니다. 전체 목록은 [기록하는 것](docs/VISION.md#what-is-recorded)에 있습니다.

## 구성

- **Chrome 확장**이 고양이를 그리고 페이지를 수집합니다.
- **Mac 앱**이 모든 기록을 저장합니다. 임베딩 모델([EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2), MLX), 벡터 색인([Qdrant Edge](https://qdrant.tech/documentation/edge/)), 낱말 색인(SQLite FTS5)을 앱 프로세스 안에서 돌립니다. 따로 설치할 서버가 없고 TCP 포트도 열지 않습니다.
- 기록은 Mac 밖으로 나가지 않습니다. 사용자의 AI(Claude Code, Codex, Gemini)를 MCP로 연결하는 기능은 뒤 단계에 들어갑니다. 기본은 꺼져 있고, 모든 호출을 기록합니다.

필요한 것: 메모리 16 GB 이상의 Apple Silicon Mac, Google Chrome.

## 문서

- [비전](docs/VISION.md): 무엇인지, 원칙, 기록하는 것, 범위 밖
- [로드맵](docs/ROADMAP.md): 단계, 통과 조건, 지금까지의 측정값
- [버전 관리와 릴리스 계획](docs/VERSIONING.md): 버전, 브랜치, PR, 릴리스
- [변경 기록](CHANGELOG.md)

## 라이선스

[Apache License 2.0](LICENSE)
