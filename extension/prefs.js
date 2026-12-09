// Download-button preferences: one position for every site, and a list of hidden hostnames.
export const DEFAULT_POS = { top: 8, right: 8 }; // px from the video's top-right corner

export function clampPos(pos, box, size) {
  const right = Math.min(Math.max(pos.right, 0), Math.max(box.width - size.width, 0));
  const top = Math.min(Math.max(pos.top, 0), Math.max(box.height - size.height, 0));
  return { top, right };
}

export const withHidden = (list = [], host, hidden) =>
  hidden ? [...new Set([...list, host])] : list.filter((h) => h !== host);
