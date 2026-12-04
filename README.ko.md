# Memex in Browser

[English](README.md)

Chrome에서 읽은 것을 Mac에 저장하는 개인 메모리입니다. 페이지 구석의 작은 고양이가 그 기록이 지금 필요할 때 알려 줍니다. 후속 단계에서는 사람과 AI가 선택한 기록을 [하나의 공동 기억](docs/VISION.md#one-memory-for-the-memex-family)에 저장합니다.

> **상태: 사전 알파.** [M1 소울](https://github.com/Two-Weeks-Team/memex-in-browser/releases/tag/v0.1.0)을 출시했고 M2a 개인 기억 저장·검색도 출시했습니다. [M1 수용 검증 기록](docs/M1_ACCEPTANCE.md)을 확인할 수 있습니다. 첫 설치용 릴리스는 M2c에서 계획합니다.

## 기능

- **뜻으로 다시 찾기:** 모든 Chrome 프로필에서 본 페이지를 한국어와 영어로 찾습니다.
- **나에 대한 위키:** 오래 읽은 페이지를 주제별로 정리합니다. 모든 문장에 원본 링크가 붙습니다.
- **YouTube 피드 기록:** 피드에 노출된 영상, 추천에서 누른 영상, 검색 결과에서 연 영상의 주제를 일주일 뒤 비교합니다. 영상 주제와 유입 경로를 저장합니다.
- **근거가 있을 때만 말하기:** "이 페이지는 5일 전 '업무' 프로필에서 12분 읽었어요." 같은 말만 합니다. 칭찬, 팁, 잡담은 하지 않습니다.

페이지 글 외에도 클릭, 페이지의 어느 부분이 얼마나 화면에 보였는지, 본 이미지, 페이지 종류와 가격 같은 페이지 특성을 기록합니다. 입력한 글과 검색 결과 페이지, 검색어 제안은 저장 대상에서 제외합니다. 마우스 움직임과 화면 녹화도 저장하지 않습니다. 전체 목록은 [기록하는 것](docs/VISION.md#what-is-recorded)에 있습니다.

## 구성

- **Chrome 확장**이 고양이를 그리고 페이지를 수집합니다.
- **Mac 앱**은 Swift MLX에서 검색용 [EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2)와 위키용 [Qwen3](https://huggingface.co/Qwen/Qwen3-0.6B)를 실행합니다. Rust 코어가 데이터베이스를 관리합니다. Chrome은 같은 Rust URL·수집 규칙을 WebAssembly로 실행합니다. 저장한 페이지, FTS5 낱말 색인, 벡터는 SQLCipher 데이터베이스 한 곳에 보관합니다. 코어는 메모리에서 벡터를 검색하고 Unix 소켓으로 연결을 받습니다.
- 개인 기억은 Mac에서 처리합니다. 후속 단계에서 MCP를 통한 선택적 AI 접근과 기록 공유가 추가됩니다. 외부 AI나 다른 구성원에게 기록을 보낼 때는 직접 승인합니다.

필요한 것: 메모리 16 GB 이상의 Apple Silicon Mac, Google Chrome.

## 읽기 대시보드

사이드 패널에서 페이지를 저장한 뒤 대시보드를 열면 읽기 주제와 출처, 날짜별 방문 횟수, 프로필별 비중을 볼 수 있습니다. 주제를 선택해 Mac에서 위키를 생성할 수 있습니다. 문장을 고르기 전에 로컬 임베딩 모델과 언어 모델로 건강·금융 주제가 포함된 원문을 검사합니다. 각 문장에 원문 링크가 붙으며 위키는 Markdown으로 저장할 수 있습니다.

기록할 Chrome 프로필마다 대시보드에서 YouTube 수집을 켭니다. 같은 화면에서 해당 프로필의 YouTube 기록을 삭제할 수 있습니다. YouTube 비교는 화면에 보인 추천, 추천에서 누른 영상, 검색 결과에서 누른 영상을 집계합니다. 기록이 7일 쌓이면 비교표를 볼 수 있습니다. 영상 ID, 주제 분류, 유입 경로, 시각, Chrome 프로필을 저장합니다. 추천에서 누른 경우 해당 노출 ID도 같이 저장합니다. 검색어는 저장 대상에서 제외합니다.

Apple Silicon 개발 환경에서 Xcode와 Metal Toolchain, Rust, `wasm-bindgen-cli` 0.2.130을 준비한 뒤 `scripts/build_app.sh`로 Mac 앱과 Chrome WebAssembly 파일을 빌드할 수 있습니다. 모델 두 개를 내려받으려면 `scripts/install_models.sh`를 실행합니다.
기존 개발용 설치를 갱신하려면 이전 앱을 종료하고 새 앱의 Rust 릴레이를 등록합니다. v0.2.0에서 같은 데이터 폴더를 사용한 등록도 갱신합니다.

```sh
app="$PWD/dist/Memex in Browser.app"
"$app/Contents/MacOS/mib-relay" install-host --app "$app"
```

빌드가 `extension/generated/reading_rules_bg.wasm`을 생성했는지 확인합니다. 그다음 `chrome://extensions`의 개발자 모드에서 빌드한 `extension` 폴더를 로드합니다. [지원 환경과 설치 마일스톤](docs/ROADMAP.md)

## 문서

- [비전](docs/VISION.md): 무엇인지, 원칙, 기록하는 것, 범위 밖
- [로드맵](docs/ROADMAP.md): 단계, 통과 조건, 지금까지의 측정값
- [버전 관리와 릴리스 계획](docs/VERSIONING.md): 버전, 브랜치, PR, 릴리스
- [변경 기록](CHANGELOG.md)

## 라이선스

[Apache License 2.0](LICENSE)
