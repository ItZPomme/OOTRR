// OoTRR item grants: gives the items other players send in an OoTRR multiworld / Archipelago game through Longshot's
// `items.grant`, at a frame where the game can take them (in play, not in a cutscene, not loading): no Navi, no button.
//
// The bridge (python, ootrr/tools/mw_longshot.py) asks through the mod's flags (src/content.ts), never through a file:
// Longshot reloads a mod whenever one of its files changes and then gives again every grant made since the last save,
// which doubled Pieces of Heart when the requests came in a file [game, 2026-12-15].
//   Code: 1 + the item's index in grants.json;  Seq: which grant it is (received item index * 4 + part + 1);
//   Req:  a new number for each request (the bridge counts it up); the mod answers Ack = Req once it took it and
//         granted it, Ack = -Req when it took it without a grant (that save already had it, see below).
//   Room: the room (31 bits of its hash), written with each request.
// A request is taken only in play (a flag write is refused elsewhere) and while none of this mod's grants waits.
// `done` (storage.save, kept with the save slot and rolled back with it) is the last Seq granted: a request the save
// has already had is answered without a grant (the bridge asks again after an older save is loaded, from the
// received counter the save keeps).
// Longshot gives again, by itself, the grants made since the last save: when the game starts and loads a save, or when
// the mod restarts [game, 2026-12-15]. The save's received counter does not have them, so the bridge asks for them too:
// a Piece of Heart would count twice. Longshot does not say which grants it gives again (the `granted` event does not
// report hearts), but they are this mod's latest grants: grants that wait in the queue without being asked by this mod
// (`items.pending()` minus its own) are the last ones of `log` (storage.global: room and Seq of each grant made), and
// are noted in `replayed` (storage.save): their requests are answered without a grant.

import files from "longshot/files";
import game from "longshot/game";
import items from "longshot/items";
import log from "longshot/log";
import storage from "longshot/storage";
import time from "longshot/time";

const LOG_KEEP = 256; // grants remembered (Longshot's queue since the last save is shorter in play)

interface Grant { room: number; seq: number }

let codes: string[] | null = null;
let inflight = 0; // this mod's own grants not given yet
let noted = 0; // grants of Longshot's own queue already noted in `replayed` since the last load

files.json("grants.json").then(
  (v) => { codes = v as string[]; },
  (e) => log.warn(`[ootrr-grant] grants.json not read: ${e}`),
);
storage.save.loaded.on(() => { noted = 0; });

function noteReplays(): void {
  const extra = items.pending() - inflight;
  if (extra <= noted) return;
  const made = (storage.global.get("log") as Grant[] | null) ?? [];
  const replayed = (storage.save.get("replayed") as Grant[] | null) ?? [];
  for (const g of made.slice(-extra)) {
    if (!replayed.some((r) => r.room === g.room && r.seq === g.seq)) replayed.push(g);
  }
  storage.save.set("replayed", replayed.slice(-LOG_KEEP));
  log.info(`[ootrr-grant] Longshot gives ${extra} grant(s) again: ${made.slice(-extra).map((g) => `#${g.seq}`).join(" ")}`);
  noted = extra;
}

time.every(0.25, () => {
  if (codes === null) return;
  try { noteReplays(); } catch (e) { log.warn(`[ootrr-grant] replays not noted yet: ${e}`); }
  const req = game.flags.get(":Req");
  if (req === 0 || Math.abs(game.flags.get(":Ack")) === req) return;
  if (items.pending() > 0) return; // a grant still waits (maybe Longshot's own, given again after a load)
  const room = game.flags.get(":Room");
  const seq = game.flags.get(":Seq");
  const item = codes[game.flags.get(":Code") - 1];
  const done = (storage.save.get("done") as number | null) ?? 0;
  const replayed = (storage.save.get("replayed") as Grant[] | null) ?? [];
  const skip = item !== undefined && (seq <= done || replayed.some((r) => r.room === room && r.seq === seq));
  if (!game.flags.set(":Ack", skip ? -req : req)) return; // not in play: asked again at the next look
  if (item === undefined) {
    log.warn(`[ootrr-grant] #${seq}: unknown code ${game.flags.get(":Code")}`);
    return;
  }
  if (skip) {
    log.info(`[ootrr-grant] #${seq}: ${item} already given in this save`);
    return;
  }
  storage.save.set("done", seq);
  const made = (storage.global.get("log") as Grant[] | null) ?? [];
  made.push({ room, seq });
  storage.global.set("log", made.slice(-LOG_KEEP));
  log.info(`[ootrr-grant] #${seq}: ${item}`);
  inflight += 1;
  items.grant(item, { count: 1 }).then(
    (r) => {
      inflight -= 1;
      if (r === "dropped") log.warn(`[ootrr-grant] #${seq}: the game would not take ${item}`);
    },
    (err) => { inflight -= 1; log.warn(`[ootrr-grant] #${seq}: ${item} failed: ${err}`); },
  );
});
