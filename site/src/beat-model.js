export function headline(item) {
  if (item.kind === "gap") return `${item.name} · Four months without a recorded payment`;
  return `${item.name} enters the top ten at #${item.rank}`;
}
