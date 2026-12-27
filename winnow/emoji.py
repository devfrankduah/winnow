"""
emoji.py: the characters that draw nothing by themselves and belong to an emoji.

A family is people joined by U+200D, and Scotland's flag is a black flag with tag characters
after it. Those characters also hide text, so scan.py and shown.py need to know which are which.
"""

from __future__ import annotations

import re

# From emoji-variation-sequences.txt and emoji-zwj-sequences.txt in Unicode 18.0: the
# emoji that U+FE0E or U+FE0F gives another style, and the parts U+200D joins into one.
STYLED = frozenset("©®‼⁉™ℹ↔↕↖↗↘↙↩↪⌚⌛⌨⏏⏩⏪⏫⏬⏭⏮⏯⏰⏱⏲⏳⏸⏹⏺Ⓜ▪▫▶◀◻◼◽◾☀☁☂☃☄☎☑☔☕☘☝"
                   "☠☢☣☦☪☮☯☸☹☺♀♂♈♉♊♋♌♍♎♏♐♑♒♓♟♠♣♥♦♨♻♾♿⚒⚓⚔⚕⚖⚗⚙⚛⚜⚠⚡⚧⚪⚫⚰⚱⚽⚾⛄"
                   "⛅⛈⛎⛏⛑⛓⛔⛩⛪⛰⛱⛲⛳⛴⛵⛷⛸⛹⛺⛽✂✅✈✉✊✋✌✍✏✒✔✖✝✡✨✳✴❄❇❌❎❓❔❕❗❣❤➕➖➗➡➰"
                   "➿⤴⤵⬅⬆⬇⬛⬜⭐⭕〰〽㊗㊙🀄🅰🅱🅾🅿🈂🈚🈯🈷🌍🌎🌏🌕🌜🌡🌤🌥🌦🌧🌨🌩🌪🌫🌬🌶🍸🍽🎓🎖🎗🎙🎚🎛🎞🎟🎧🎬🎭"
                   "🎮🏂🏄🏆🏊🏋🏌🏍🏎🏔🏕🏖🏗🏘🏙🏚🏛🏜🏝🏞🏟🏠🏭🏳🏵🏷🐈🐕🐟🐦🐿👁👂👆👇👈👉👍👎👓👪👽💣💰💳💻💿📋📚📟📤📥"
                   "📦📪📫📬📭📷📹📺📻📽🔈🔍🔒🔓🕉🕊🕐🕑🕒🕓🕔🕕🕖🕗🕘🕙🕚🕛🕜🕝🕞🕟🕠🕡🕢🕣🕤🕥🕦🕧🕯🕰🕳🕴🕵🕶🕷🕸🕹🖇🖊🖋"
                   "🖌🖍🖐🖥🖨🖱🖲🖼🗂🗃🗄🗑🗒🗓🗜🗝🗞🗡🗣🗨🗯🗳🗺😐🚇🚍🚑🚔🚘🚭🚲🚹🚺🚼🛋🛍🛎🛏🛠🛡🛢🛣🛤🛥🛩🛰🛳")
JOINED = frozenset("↔↕☠♀♂⚕⚖⚧⛓⛹✈❄❤➡⬛🌈🌫🌾🍄🍋🍳🍼🎄🎓🎤🎨🏃🏄🏊🏋🏌🏫🏭🏳🏴🏻🏼🏽🏾🏿🐈🐕🐦🐰🐻👁👦👧👨👩👮👯"
                   "👰👱👳👷💁💂💆💇💋💥💨💫💻💼🔥🔧🔬🕵🗨😮😵😶🙂🙅🙆🙇🙋🙍🙎🚀🚒🚣🚴🚵🚶🟩🟫🤝🤦🤵🤷🤸🤹🤼🤽🤾🦯🦰🦱🦲🦳🦸"
                   "🦹🦺🦼🦽🧍🧎🧏🧑🧒🧔🧖🧗🧘🧙🧚🧛🧜🧝🧞🧟🩰🩹🫯🫲")
# A subdivision's flag is U+1F3F4, its code in tag letters, then CANCEL TAG. Only England,
# Scotland and Wales are in Unicode's recommended (RGI) set, and only those pass: allowing any
# well-formed code would let a chain of made-up flags carry any lowercase text, up to 7 letters
# per flag.
SUBDIVISION_FLAG = re.compile("\U0001F3F4(?:" + "|".join(
    "".join(chr(0xE0000 + ord(c)) for c in code) for code in ("gbeng", "gbsct", "gbwls")) + ")\U000E007F")


def is_part_of_one(text: str, i: int) -> bool:
    """True if text[i] gives an emoji its style or joins two of them into one. A screen draws
    those, as the emoji."""
    before, after = text[i - 1:i], text[i + 1:i + 2]
    if text[i] in "\ufe0e\ufe0f":
        return before in STYLED or before in tuple("#*0123456789") and after == "\u20e3"
    if text[i] == "\u200d":
        if before == "\ufe0f":
            before = text[i - 2:i - 1]
        return before in JOINED and after in JOINED
    return False
