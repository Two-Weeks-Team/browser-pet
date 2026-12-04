# Independent review of the Memex vision and roadmap

## Review record

Claude reviewed the local `docs/vision-roadmap` changes based on `999db36e11b52ff785dbb4de19921117f15d72fa` on 2026-12-04. The report below is the review as received. Its line references identify the reviewed draft. The [project status](../PROJECT-STATUS.md) records what changed and what is still open.

읽기 전용으로 검토했습니다. 파일, 브랜치, 원격 상태는 바꾸지 않았습니다. 대상 경로에는 AGENTS.md나 CLAUDE.md 같은 저장소 지침 파일이 없습니다.

## 판정
- **의도: 부분 충족.** 사람과 AI가 함께 참여한다는 점, 사람이 기록을 검토한다는 점, 기여자·승인자·출처를 남긴다는 점, 공유를 각자 선택한다는 점, 개인 기록은 로컬에 둔다는 점은 VISION.md:20-28에 들어가 있습니다. 빠진 것은 네 가지입니다. 우리가 지금 내리는 결정을 0.7.0 전까지 어디에 남기는지 정해져 있지 않습니다(I2). AI 참여자의 신원을 무엇으로 정하는지 없습니다. 여러 사람이 함께 만든 기록을 공유할 때의 동의 절차가 없습니다. 철회로 되돌릴 수 있는 범위와 한계도 적혀 있지 않습니다(I6, I7).
- **목적: 부분 충족.** 개인 브라우징 기억에서 AI 접근, 음성, 공동 기억으로 이어지는 흐름은 ROADMAP.md:3과 VISION.md:38에서 일관됩니다. 다만 개요와 원칙 몇 곳이 공동 기억 방향과 어긋납니다. 해당 위치는 README의 "Mac 안에만" 문구, 외부 전송 동의 단위, 그리고 "서버 없음"과 "TCP 포트 없음" 원칙입니다(I1, I7, I9).
- **로드맵: M0–M4는 실행할 수 있습니다(경미한 수정 필요). M5a는 조건부로 실행할 수 있습니다. M5b는 지금 문안으로는 통과 여부를 판정할 수 없습니다.** M5a는 검증 격리, 출처 고정, 삭제와 이력 규칙을 보완하면 됩니다(I3–I5). M5b는 권한 표, 승인 규칙, 신원, 공유 구조의 위협 모델이 정의되어 있지 않습니다(I6, I7). M1 상태 기록은 사실과 맞습니다(아래 M1 대조).

## M1 대조 (d625fbb:docs/M1_ACCEPTANCE.md, PR #2, CI)
- 성공 기록:
  - PR #2 head는 d625fbb이고 CI run 47223469003은 success입니다. 이 CI는 test job만 돌렸고 CodeRabbit은 skipped였습니다.
  - CI에서 실행된 것: pytest 324 passed, node 68 passed, swift 16 tests 0 failures, check_versions exit 0 (M1_ACCEPTANCE.md:17-28).
  - 로컬에서만 실행된 것: E2E 22 passed(역순 실행도 22 passed), 단독 restart 시험 1 passed, build_app.sh 서명 검증 ok.
- 실제 Chrome에서 아직 확인하지 않은 항목은 세 가지입니다(M1_ACCEPTANCE.md:34,39,40,251-272).
  - ① 실제 Google Chrome 세 프로필 연결
  - ⑥의 마지막 단계: 실제 Chrome이 manifest를 읽고 실제 프로필에서 연결되는지
  - ⑦ 권한 프롬프트에서 "Allow"를 누르고 "허용됨"이 표시되는지. ⑦은 기록상 Partial입니다.
- ROADMAP.md:94의 서술은 위 내용과 맞습니다. 다만 표현을 다듬을 곳이 있습니다(m3).

## 발견 사항

### Important
**I1. 외부 전송의 동의 단위가 문서끼리 모순됩니다.** VISION.md:32, :81 / ROADMAP.md:154-163 (M3)
- 영향: VISION.md:81은 항목과 목적지를 명시적으로 승인하지 않은 전송을 실패로 규정합니다. 그런데 M3 기준 1–4에서는 클라이언트를 켜면 search_memory 결과가 항목별 승인 없이 클라우드 모델로 넘어갑니다. 지금 문안대로라면 M3를 통과하는 순간 VISION.md:81 실패 조건에 해당합니다.
- 변경: 동의를 두 층으로 정의합니다.
  - (a) MCP 읽기: 클라이언트·도구·범위를 켜는 것을 동의로 보고, 노출 로그를 남깁니다.
  - (b) hand-off와 구성원 공유: 항목별 미리보기와 승인을 받습니다.
- 그다음 VISION.md:32, :81을 이 정의에 맞춰 고칩니다. 반대로 항목별 승인을 유지하려면 M3에 호출별 승인 기준을 추가해야 합니다.

**I2. 지금 우리가 내리는 결정과 이유를 남기는 방식이 없습니다.** VISION.md:22, :28 / ROADMAP.md:184
- 영향: 결정이 지금 여러 곳에 흩어져 있습니다. M1_ACCEPTANCE.md의 "Plan deviations and rulings", PR 리뷰 스레드, 이슈 #3의 M1 범위 규칙이 그 예입니다. 0.7.0 전까지 "우리는 이미 그 일부"라는 의도가 실제로 실천되지 않습니다. 새 세션은 결국 옛 대화 맥락에서 결정을 복원하게 되는데, 이것이 바로 VISION.md:84의 실패 조건입니다. M5a 기준 1은 합성 테스트 대화만 사용하므로 실제 출처 데이터로 시험할 수도 없습니다.
- 변경:
  - 이번 docs PR에 결정 기록 형식을 추가합니다. 예: docs/decisions/NNNN-*.md에 결정, 이유, 근거(커밋 SHA, PR·이슈 permalink), 제안자(사람 또는 AI: client·model·session), 승인자, 날짜, supersedes를 적습니다.
  - "개인 기억을 먼저, 공동 기억을 다음에" 만든다는 결정을 0001로 남깁니다.
  - M5a 기준 1을 바꿉니다. 이 결정 로그를 출처 정보를 보존한 채 가져오고, 그 기록으로 새 세션 시험을 하게 합니다.

**I3. M5a 검증에 격리 조건과 판정 기준이 부족합니다.** ROADMAP.md:184-186
- 영향:
  - 새 세션의 AI가 저장소의 ROADMAP.md, CLAUDE.md, AI 자체 메모리, 이전 대화를 읽고 답해도 통과로 보입니다.
  - "explains"를 무엇으로 판정할지 정해져 있지 않습니다.
  - LLM 응답은 매번 달라질 수 있는데 이를 다루는 조건이 없습니다.
  - 기준 1의 기록에는 다음 단계가 들어가지 않습니다. 그래서 기준 2의 "identifies the next step from the record"를 기록만으로 만족할 수 없습니다.
- 변경:
  - 저장소 checkout, 이전 대화, AI 메모리가 없는 세션에서 시험합니다.
  - 답변에 Memex 기록 ID와 출처 인용을 요구하고, 노출 로그로 그 기록을 실제로 조회했는지 확인합니다.
  - 기대 답변과 채점 기준을 미리 등록하고, N회 반복해 모두 통과해야 하게 합니다.
  - 기준 1의 기록에 "다음 단계" 필드를 넣습니다.

**I4. 출처를 나중에도 열어볼 수 있는지 정의되어 있지 않습니다.** VISION.md:24, :26 / ROADMAP.md:180, :184
- 영향: Claude Code나 Codex의 대화는 그 클라이언트의 로컬 transcript에 남습니다. 다른 클라이언트나 다른 구성원은 그 출처를 열 수 없고, 링크는 시간이 지나면 깨집니다. 그러면 "출처를 확인하며 이어간다"가 성립하지 않습니다.
- 변경:
  - 기록에 승인된 출처 발췌와 고정된 위치를 함께 저장합니다. 위치는 커밋 SHA, permalink, transcript 경로와 해시입니다.
  - 기준을 추가합니다. 다른 클라이언트나 구성원이 출처를 열거나 발췌 해시를 검증할 수 있어야 하고, 출처를 쓸 수 없을 때 표시할 상태를 정의합니다.

**I5. 삭제·철회 규칙이 이력 추적과 충돌합니다.** ROADMAP.md:180, :186, :188, :199 / VISION.md:25-26
- 영향: 원래 결정을 지우면 기준 3의 "trace to the original"이 깨집니다. 기여자가 자기 기여를 철회하는 경우는 정의도, 검증도 없습니다. 사용자께서 직접 짚은 "철회" 항목이 여기에 해당합니다.
- 변경:
  - tombstone 규칙을 정의합니다. 내용은 제거하고 삭제자·시각·사유는 남길지, 무엇까지 지울지 정합니다. 이를 참조하는 후속 결정이 어떻게 보일지도 정합니다.
  - M5b에 기준을 추가합니다. 기여자가 자기 기여를 철회하면 파생 요약, 임베딩, 캐시를 다시 생성하는지 확인합니다.

**I6. M5b의 권한·승인·신원이 정의되지 않아 통과 여부를 판정할 수 없습니다.** ROADMAP.md:192-200
- 영향: 기준 2의 "permission matrix", 기준 3의 "approved version", 기준 1의 "member accounts"가 어디에도 정의되어 있지 않습니다. 정의되지 않은 것들은 다음과 같습니다.
  - 누가 승인하는지
  - AI 참여자를 무엇으로 식별하는지: client, model, session, 후원 구성원 중 무엇인지
  - 구성원을 내보낼 때 그 사람의 AI 클라이언트와 기기도 함께 해제되는지
  - 공동 대화에서 나온 기록에 다른 구성원의 발언이 들어갈 때 그 사람의 동의를 받는지
- 변경:
  - M5b 범위에 역할 표를 넣습니다: 소유자, 승인자, 기여자, 읽기 전용, 외부인. AI 참여자는 후원 구성원, client, model, session으로 식별합니다.
  - 승인 규칙을 정합니다. 예: 기여자 외 1인 승인.
  - 신원과 기기 등록 방식, 공동 발언 동의를 정의합니다.
  - 구성원을 내보내면 그 사람의 AI와 기기도 함께 해제되는지 기준 4에 넣습니다.

**I7. 공동 기억 구조가 원칙과 충돌하고, 위협 모델이 없습니다.** VISION.md:33 / ROADMAP.md:41, :192 / VISION.md:25
- 영향:
  - M5b에는 네트워크가 필요합니다. 하지만 "별도 서버 없음"과 "TCP 포트 없음" 원칙이 어디까지 적용되는지 범위가 정해져 있지 않습니다.
  - 전송 중과 저장 중에 누가 내용을 읽을 수 있는지 정해져 있지 않습니다. 동기화 운영자도 여기에 포함됩니다.
  - 이미 다른 구성원의 기기나 AI 공급자에게 간 데이터는 회수할 수 없습니다. 그런데 VISION.md:25의 "Access can be revoked"는 이 한계 없이 약속합니다.
- 변경:
  - 위 두 원칙을 개인 기억 파이프라인 범위로 한정합니다.
  - M5b 착수 조건으로 구조 결정 기록을 요구합니다. 여기에는 E2E 암호화, 운영자가 내용을 읽지 못함, 구성원을 내보낼 때 키 교체가 포함되어야 합니다.
  - 철회는 앞으로의 접근만 막는다고 명시하고, 공유하기 전에 구성원에게 보여줍니다.
  - 내보낸 뒤 다시 접속하지 않는 구성원은 새 기록을 읽을 수 없는지 확인하는 기준을 추가합니다.

**I8. 개인 기억에서 공동 기억으로 넘기는 과정이 검증되지 않습니다.** VISION.md:22("what we read together") / ROADMAP.md:192, :197
- 영향: 지금 기준은 결정 기록만 다룹니다. 개인 기록에서 읽은 페이지나 발췌를 공유하는 경로는 검증하지 않습니다. 이때 선택한 필드만 나가고, 프로필·체류 시간·클릭·방문 시각 같은 개인 메타데이터는 기본으로 빠지는지가 확인되지 않습니다. 그런데 이 경로가 의도의 핵심입니다.
- 변경: M5a나 M5b에 기준을 추가합니다. 개인 기억의 한 항목을 공유했을 때 선택한 필드와 원본 URL만 공동 기억에 들어가고 개인 메타데이터는 남지 않는지 확인합니다.

**I9. README와 VISION 개요가 새 방향과 맞지 않습니다.** README.md:5, :22 / README.ko.md:5, :22 / VISION.md:5, :65
- 영향: "on your Mac only", "Nothing from the memory leaves the Mac" 같은 문구가 M5의 선택적 공유와 모순됩니다. README에는 공동 기억 방향이 아예 없고, "Who it is for"는 개인 사용자만 대상으로 적고 있습니다. M1 브랜치의 README(d625fbb)에도 "on your Mac only"가 있습니다.
- 변경:
  - 문구를 "개인 기억은 Mac에 두고, 뒤 단계에서 AI·구성원과의 공유를 선택적으로 추가한다"로 바꿉니다.
  - 두 README에 VISION.md#one-memory-for-the-memex-family 링크를 한 줄 넣고, Documents 목록의 Vision 설명을 갱신합니다.
  - VISION.md:65에 나중 단계의 대상으로 그룹을 추가합니다.

### Minor
- **m1. 단계 의존성이 실제보다 넓게 걸려 있습니다.** ROADMAP.md:3 / VISION.md:38
  - M5a는 M2a와 M3가 필요하지만 M4(음성)에는 의존하지 않습니다. 그런데 순차 게이트 때문에 가족 목표가 음성 엔진 선정이 끝날 때까지 막힙니다.
  - 의존성을 명시하거나(M5a ← M2a, M3), M4와 M5a의 순서를 바꿀 수 있게 하는 것을 권합니다. 어느 쪽으로 할지는 판단할 사항입니다.
- **m2. 미완료 승인 항목과 병합·릴리스의 순서가 불분명합니다.** ROADMAP.md:21 / VERSIONING.md:51, :59-63
  - 소유자 확인을 병합할 exact head에서 병합 전에 하는지 명시해야 합니다. 병합 후에 한다면 그 확인이 끝난 뒤에만 태그한다고 명시해야 합니다.
- **m3. M1 기록의 표현을 다듬을 곳이 있습니다.**
  - ROADMAP.md:94: "passed CI … reports 22 passing E2E"는 E2E가 CI에서 돈 것처럼 읽힙니다. E2E와 서명은 로컬에서 실행되었고 ⑦은 Partial이라고 밝히는 것을 권합니다.
  - ROADMAP.md:92의 "distinct IDs"는 "distinct profile IDs (same extension ID)"로 고치는 것이 정확합니다.
  - ROADMAP.md:88의 기준 5는 승인 기록의 ⑤(M1_ACCEPTANCE.md:38, 모든 행에 rule과 reason을 요구)보다 좁습니다. 둘 중 하나로 맞춰야 합니다.
- **m4. M0 상태가 실제와 맞지 않습니다.** ROADMAP.md:7, :61. M0이 "Done"으로 표시되어 있지만 이미지 측정은 아직 진행 중입니다. 이 문제는 이번 변경 전부터 있던 것입니다. "Done (text); image pending, required before M2a #12" 같은 표시를 권합니다.
- **m5. M4·M5a·M5b에 별도 Verification 절이 없습니다.**
  - M5b 기준 1의 "two fresh member accounts"가 같은 Mac인지 두 대의 Mac인지 모호합니다.
  - 예전 1.0 절의 "Merging records from several Macs …" 문장이 삭제되었습니다. 그 결과 한 사용자의 여러 Mac 병합을 맡는 단계가 없어졌습니다(VISION.md:74).
  - 1.0(ROADMAP.md:204)에 공유 구조의 보안 검토가 없습니다.
- **m6. PR #1과 PR #2 사이에 병합 충돌이 납니다.** 두 PR 모두 8d524f5에서 갈라졌습니다. git merge-tree로 확인한 결과 README.md와 CHANGELOG.md에서 충돌합니다. 승인 기록(M1_ACCEPTANCE.md:293)은 CHANGELOG 충돌만 예상하고 있습니다. M1을 병합한 뒤에는 ROADMAP.md:8의 "In review" 상태도 갱신해야 합니다.
- **m7. GitHub milestone이 M4까지만 있습니다.** ROADMAP.md:3은 단계마다 milestone으로 추적한다고 적고 있는데, M5a와 M5b milestone이 없습니다. 원격 쓰기라 만들지 않았습니다.

## 확인하지 못한 부분
- 제품 코드 실행, M1 승인 기록의 재현, 실제 Chrome 확인은 하지 않았습니다. 기록에 적힌 값을 그대로 대조했습니다.
- PR #1의 리뷰와 코멘트, 그리고 각 GitHub 링크의 대상 내용은 열어보지 않았습니다. PR #2의 상태와 head SHA, CI run 결과만 gh로 확인했습니다.
- 앵커 #m5a-shared-project-memory--070은 GitHub 앵커 규칙으로 맞는지 판단했을 뿐, 렌더링된 페이지에서 확인하지는 않았습니다.
- MCP와 Chrome 동작은 문서에 적힌 대로만 보았고, 외부 문서와 대조하지 않았습니다.
