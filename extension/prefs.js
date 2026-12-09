// Download-button preference: the hostnames the button is hidden on.
// (content.js keeps its own copy of this one-liner: content scripts cannot import modules.)
export const withHidden = (list = [], host, hidden) =>
  hidden ? [...new Set([...list, host])] : list.filter((h) => h !== host);
