# Tricks

A trick is something a skilled player can do that the logic does not ask for by default. The player turns it on
(app: **Tricks** tab; plandomizer: Settings > Tricks; command line: `--set tricks=name1,name2`), and the rules that
call `trick(name)` then accept it.

**A trick that no rule calls does nothing.**

## 1. Declare it

`ootrr/data/tricks.json`, **at the end** of `tricks` (settings strings store a trick's position):

```json
"my_trick": {"title": "Shown in the app", "description": "Shown when hovering the row."}
```

## 2. Use it in a rule

`trick(name)` is true when the player turned the trick on. Add it with `or` next to what it replaces, and keep the
parentheses (`and` binds tighter than `or`).

```
"can_see_invisible or trick(lensless_wasteland)"
"is_adult and can_use(Iron_Boots) and (can_use(Zora_Tunic) or trick(fewer_tunic_requirements))"
```

When many rules need the same trick, make a helper in `data/helpers.json` and use its name:

```json
"botw_can_see": "can_see_invisible or trick(botw_lensless)"
```

## Where the four declared tricks are wired

| Trick | Rules |
|---|---|
| `fewer_tunic_requirements` | helper `water_tunic`: the Water Temple's doors and checks, the underwater part of the Gerudo Proving Grounds, the Zora's Fountain bottom Heart Piece |
| `lensless_wasteland` | `data/world/overworld.json`, exit `Haunted Wasteland` -> `Desert Colossus` |
| `reverse_wasteland` | `data/world/overworld.json`, exit `Desert Colossus` -> `Haunted Wasteland` (adult), which only exists with the trick |
| `botw_lensless` | helper `botw_can_see`: the Bottom of the Well chests and small keys (`data/world/chests.json`, `data/keys.json`) |

None of them is validated in game yet.

## Check

```powershell
python -m ootrr --check
```

```powershell
python -m unittest discover -s tests
```

Then try the trick in game before offering it: the logic only knows what the rule says.
The in-game native generator ignores tricks.
