// The grant mod's flags, made while the game starts: five Int flags of the game's own flag list, named
// `M<FNV-1a of the mod id, 8 hex digits>.<id>` (`longshot_profile.grant_flag`). The OoTRR bridge writes Room / Req / Seq / Code
// through Longshot's control pipe, as it writes the game's own flags; the mod writes Ack. Not saved: they live while
// the game runs. See src/main.ts.

import content from "longshot/content";

for (const id of ["Room", "Req", "Seq", "Code", "Ack"]) content.flag({ id, kind: "int" });
