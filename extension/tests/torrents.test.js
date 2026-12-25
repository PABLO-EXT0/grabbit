import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { isTorrent, takeTorrent } from "../torrents.js";

let calls, reply, body;

beforeEach(() => {
  calls = [];
  reply = { ok: true };
  body = "d4:infode";
  globalThis.fetch = async () => new Response(body);
  globalThis.chrome = {
    downloads: {
      pause: async () => calls.push("pause"),
      resume: async () => calls.push("resume"),
      cancel: async () => calls.push("cancel"),
      erase: async () => calls.push("erase"),
    },
    runtime: { sendNativeMessage: async (host, message) => (calls.push(message.type), reply) },
  };
});

const download = { id: 1, state: "in_progress", url: "https://files.example/a.torrent?k=1" };

test("knows a torrent by its type or name", () => {
  assert.ok(isTorrent(download));
  assert.ok(isTorrent({ url: "https://x.example/get", mime: "application/x-bittorrent" }));
  assert.ok(!isTorrent({ url: "https://x.example/film.mkv" }));
});

test("hands it to the app and drops the browser's copy", async () => {
  await takeTorrent(download, new Set());
  assert.deepEqual(calls, ["pause", "torrent", "cancel", "erase"]);
});

test("leaves it in the browser when the app refuses or it is no torrent", async () => {
  reply = { ok: false, error: "Unknown request." };
  await takeTorrent(download, new Set());
  assert.deepEqual(calls, ["pause", "torrent", "resume"]);
  calls = [];
  body = "<html>log in</html>";
  await takeTorrent(download, new Set());
  assert.deepEqual(calls, ["pause", "resume"]);
});
