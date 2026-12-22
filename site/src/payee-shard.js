/** Same FNV-1a hash as core.publish.payee_shard: which transactions file holds a payee. */
export function payeeShard(name, shards) {
  let h = 0x811c9dc5;
  for (const byte of new TextEncoder().encode(name)) h = Math.imul(h ^ byte, 0x01000193) >>> 0;
  return h % shards;
}
