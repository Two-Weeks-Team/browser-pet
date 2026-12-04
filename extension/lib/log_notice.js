// The line under the side panel's log: nothing yet, some rows left out (too big for one reply), or none.

export function logNotice({ count, truncated }) {
  if (truncated) return { hidden: false, text: "일부 기록을 생략했어요." };
  if (count === 0) return { hidden: false, text: "아직 기록이 없어요." };
  return { hidden: true, text: "" };
}
