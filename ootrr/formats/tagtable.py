"""RSDB `Tag` table: the tags of every actor (e.g. `NpcThroughGround`, a shop keeper standing through the floor).

`PathList` holds one (folder, name, extension) triple per row, the rows sorted by triple; `BitTable` holds one bit
per row and tag of `TagList`: bit `row * len(TagList) + tag`, least significant bit first. `RankTable` is left as is.
"""

from __future__ import annotations

ACTOR_ROW = ("Work/Actor/", ".engine__actor__ActorParam.gyml")


def copy_actor_tags(table: dict, copies: dict[str, str], tag: str = "", tagged: tuple[str, ...] = ()) -> None:
    """Gives each new actor the tags of another one, in place. copies: {new actor: source actor}. `tag`, one of
    `TagList`, is then set on every actor of `tagged` (which gets a row if it has none)."""
    paths, count = table["PathList"], len(table["TagList"])
    bits = int.from_bytes(bytes(table["BitTable"]), "little")
    mask = (1 << count) - 1
    rows = {tuple(paths[i:i + 3]): (bits >> (i // 3 * count)) & mask for i in range(0, len(paths), 3)}
    folder, extension = ACTOR_ROW
    for name, source in copies.items():
        key = (folder, source, extension)
        if key not in rows:  # an actor without any tag (most rocks and trees): neither has its copy
            continue
        rows[(folder, name, extension)] = rows[key]
    if tagged:
        bit = 1 << list(table["TagList"]).index(tag)
        for name in tagged:
            key = (folder, name, extension)
            rows[key] = rows.get(key, 0) | bit
    out = 0
    for index, key in enumerate(sorted(rows)):
        out |= rows[key] << (index * count)
    table["PathList"] = type(paths)(part for key in sorted(rows) for part in key)
    table["BitTable"] = type(table["BitTable"])(out.to_bytes((len(rows) * count + 7) // 8, "little"))
