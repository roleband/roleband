/** The change from one list to another, made to a third: what `to` adds is
 *  added and what it lacks is taken off, leaving everything else. */
export const listChange = <T>(from: readonly T[], to: readonly T[]) => (was: readonly T[]): T[] => [
  ...was.filter((one) => to.includes(one) || !from.includes(one)),
  ...to.filter((one) => !from.includes(one) && !was.includes(one)),
];
