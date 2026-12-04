# Memex in Browser

[English](README.md)

Chrome에서 읽은 것을 Mac에 저장하는 개인 메모리입니다. 페이지 구석의 작은 고양이가 그 기록이 지금 필요할 때 알려 줍니다. 후속 단계에서는 사람과 AI가 선택한 기록을 [하나의 공동 기억](docs/VISION.md#one-memory-for-the-memex-family)에 저장합니다.

> **상태: 사전 알파.** [M1 소울](https://github.com/Two-Weeks-Team/memex-in-browser/releases/tag/v0.1.0)을 출시했고 M2a 개인 기억 기능을 개발 중입니다. [M1 수용 검증 기록](docs/M1_ACCEPTANCE.md)을 확인할 수 있습니다. 첫 설치용 릴리스는 M2c에서 계획합니다.

## 하려는 일

- **뜻으로 다시 찾기:** 모든 Chrome 프로필에서 본 페이지를 한국어와 영어로 찾습니다.
- **나에 대한 위키:** 오래 읽은 페이지를 주제별로 정리합니다. 모든 문장에 원본 링크가 붙습니다.
- **YouTube 피드 기록:** 피드에 노출된 영상, 추천에서 누른 영상, 검색 결과에서 연 영상의 주제를 일주일 뒤 비교합니다. 영상 주제와 유입 경로를 저장합니다.
- **근거가 있을 때만 말하기:** "이 페이지는 5일 전 '업무' 프로필에서 12분 읽었어요." 같은 말만 합니다. 칭찬, 팁, 잡담은 하지 않습니다.

페이지 글 외에도 클릭, 페이지의 어느 부분이 얼마나 화면에 보였는지, 본 이미지, 페이지 종류와 가격 같은 페이지 특성을 기록합니다. 입력한 글과 검색 결과 페이지, 검색어 제안은 저장 대상에서 제외합니다. 마우스 움직임과 화면 녹화도 저장하지 않습니다. 전체 목록은 [기록하는 것](docs/VISION.md#what-is-recorded)에 있습니다.

## 구성

- **Chrome 확장**이 고양이를 그리고 페이지를 수집합니다.
- **Mac 앱**에서 [EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2)를 MLX로 실행합니다. 저장한 페이지, FTS5 낱말 색인, 벡터는 SQLCipher 데이터베이스 한 곳에 보관합니다. 코어는 메모리에서 벡터를 검색하고 Unix 소켓으로 연결을 받습니다.
- 개인 기억은 Mac에서 처리합니다. 후속 단계에서 MCP를 통한 선택적 AI 접근과 기록 공유가 추가됩니다. 외부 AI나 다른 구성원에게 기록을 보낼 때는 직접 승인합니다.

필요한 것: 메모리 16 GB 이상의 Apple Silicon Mac, Google Chrome.

## 문서

- [비전](docs/VISION.md): 무엇인지, 원칙, 기록하는 것, 범위 밖
- [로드맵](docs/ROADMAP.md): 단계, 통과 조건, 지금까지의 측정값
- [버전 관리와 릴리스 계획](docs/VERSIONING.md): 버전, 브랜치, PR, 릴리스
- [변경 기록](CHANGELOG.md)

## 라이선스

[Apache License 2.0](LICENSE)
