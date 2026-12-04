# Supported commands

A deployment consists of one card phrase followed by one location phrase. Try “valk middle”, “hog left bridge” or “fire ball right tower”. The active practice deck contains Valkyrie, Fireball, Hog Rider, Musketeer, The Log, Skeletons, Ice Spirit and Cannon. The parser recognizes additional dictionary cards and the controller checks the observed hand before each play. Spells can target enemy tower zones. Troops and buildings use friendly zones.

Locations include middle, left bridge, right bridge, left back, right back, behind king, left tower and right tower. “Mid”, “center”, “behind left tower” and “back middle” are examples of aliases.

Separate moves with **then**, **and**, **next**, **also** or **after**. Filler phrases are optional. A partial “valk left” waits because “left back” is also legal. A final or separator closes the clause. Inside a clause, an unknown token invalidates the command.

**Pause**, **cancel** and **stop** halt the controller and clear queued work. **Resume** enables new commands.

| Group | Example commands |
| --- | --- |
| Play | start battle, training camp, party mode, two versus two, friendly battle, play again, leave |
| Tabs | shop, cards, home, clan, events |
| Decks and chests | deck two, chest one, open chest, open chest four, collect reward |
| Card actions | upgrade card, card info |
| Dialogs | confirm, close, back, okay, skip |
| Emotes and scrolling | emote one, scroll up, scroll down, scroll left, scroll right |
| Views | settings, profile, trophy road, quests, chat, battle log, leaderboard |

The dashboard metadata endpoint GET /api/play/meta lists the full active deck, aliases, location fractions and UI number/screen rules. The Cards screen lists the phrases for each deck card. There are no purchase commands.
