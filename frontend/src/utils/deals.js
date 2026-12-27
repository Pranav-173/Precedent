// Keep new deals first, even if the list already contains the same IDs.
export function mergeDeals(created, listed) {
  const ids = new Set(created.map((deal) => deal.id));
  return [...created, ...listed.filter((deal) => !ids.has(deal.id))];
}
