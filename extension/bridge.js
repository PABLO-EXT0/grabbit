/**
 * Stub: logs what would be sent. Phase 4 replaces this with native messaging.
 * `item` is a detected item plus `cookies` (chrome.cookies.Cookie[]).
 */
export async function sendToApp(item) {
  const { cookies, ...rest } = item;
  // cookie values are secrets: log only how many there are
  console.log("[grabbit] sendToApp (stub)", { ...rest, cookieCount: cookies.length });
  return { ok: true, stub: true };
}
