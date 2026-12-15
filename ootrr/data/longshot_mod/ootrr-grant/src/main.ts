// OoTRR item grants. The OoTRR bridge (python, ootrr/tools/mw_longshot.py) rewrites inbox.json in this mod's folder:
//   {"v": 1, "room": "<room hash>", "ts": <unix seconds, refreshed every few seconds>,
//    "items": [{"n": <received index>, "grants": [["Item_Ocarina_Fairy", 1], ...]}]}
// Each entry is given once per save: the save slot's own data (storage.save) remembers the room and the next index, so
// loading an older save gives the later items again, as the bridge's own counter does. Longshot gives each grant at a
// frame where the game can take an item (in play, not in a cutscene, not loading): no Navi, no button pressed.
// docs/MULTIWORLD.md, "Received items given by Longshot's grant".

import files from "longshot/files";
import items from "longshot/items";
import log from "longshot/log";
import storage from "longshot/storage";
import time from "longshot/time";

// An inbox written before this game started is a file of an earlier session (another room, maybe): ignored. The bridge
// writes it when it connects to the running game and whenever an item is added (not on a timer: Longshot reloads a mod
// whenever one of its files changes).
const SLACK = 5; // seconds of clock difference allowed

interface Entry { n: number; grants: [string, number][] }
interface Inbox { v?: number; room?: string; ts?: number; items?: Entry[] }
interface Progress { room: string; next: number }

let reading = false;
let note = "";
function say(text: string): void {
  if (text !== note) { note = text; log.info(`[ootrr-grant] ${text}`); }
}

function progress(): Progress {
  const p = storage.save.get("progress") as Progress | null;
  return p && typeof p.room === "string" && typeof p.next === "number" ? p : { room: "", next: 0 };
}

function take(inbox: Inbox): void {
  if (inbox.v !== 1 || typeof inbox.room !== "string" || !inbox.room) return say("inbox.json is not a version 1 inbox");
  if (typeof inbox.ts !== "number" || inbox.ts < time.gameStarted() - SLACK) return; // not written for this game
  let p = progress();
  if (p.room === "") p = { room: inbox.room, next: 0 };
  else if (p.room !== inbox.room) return say(`this save belongs to room ${p.room}, the bridge is in room ${inbox.room}`);
  const todo = (inbox.items ?? []).filter((e) => e.n >= p.next).sort((a, b) => a.n - b.n);
  for (const e of todo) {
    p = { room: p.room, next: e.n + 1 }; // counted as given at once: Longshot's queue keeps the grants until they are taken
    storage.save.set("progress", p);
    for (const [item, count] of e.grants) {
      log.info(`[ootrr-grant] #${e.n}: ${item} x${count}`);
      items.grant(item, { count }).then(
        (r) => { if (r === "dropped") log.warn(`[ootrr-grant] #${e.n}: the game would not take ${item}`); },
        (err) => log.warn(`[ootrr-grant] #${e.n}: ${item} failed: ${err}`),
      );
    }
  }
}

time.every(0.5, () => {
  if (reading) return;
  reading = true;
  files.json("inbox.json").then(
    (v) => { reading = false; try { take(v as Inbox); } catch (e) { say(`not usable yet: ${e}`); } },
    () => { reading = false; }, // no inbox yet: no bridge has written one
  );
});
