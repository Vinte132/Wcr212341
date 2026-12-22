"""Hand-authored test responses for book.json only. No model or network."""
import json
import sys

REPLIES = [
    {
        "draft": "Sela stopped. Sela looked. Sela frowned. The pin was gone from the gearing. "
                 "She put the spare in and opened the lock before climbing the tower.",
        "critique": "Let the wear on the mechanism show Sela where the pin went. "
                    "Carry the sound of the gearing into the next scene.",
        "revision": """By the time the launch pulled away, Sela had both sleeves rolled up and her cheek against the iron housing of the lock.

High tide had left a fringe of weed on the teeth of the wheel. Each time she eased the handle forward, the weed went round with it and the gate stayed put. She scraped a thumbnail across the end of the shaft. Under the grease she found an empty hole with a bright nick in the rim.

There ought to have been a pin through it.

She took the spare from the little tin wired to the handle. Someone had folded a square of newspaper round it to keep it from rattling. Sela recognised the football scores from the week her father had retired.

It took a few taps with the back of her spanner to seat the pin. On the next turn the gate came up trailing a green curtain of river water. She could still hear the steady clack of the wheel as she climbed the stairs to the tower.""",
    },
    {
        "draft": "Sela took the signal lamp down to the landing. Everyone stared. "
                 "Everyone gasped. Everyone cheered. She told Ivo the lock was open.",
        "critique": "Keep the exchange between Sela and Ivo. Give him a practical reason to ask about the repair.",
        "revision": """The signal lamp was warm from the morning sun. Sela carried it down the outside steps to the landing, where Ivo was coming along with a bag of tools over his shoulder.

“Lock’s open,” she called. “Bring them through.”

He put the bag down to take the lamp. “What did you end up using?”

“The spare.”

“From that tin?”

She nodded.

“Then we’ve got until the ironmonger shuts to find another one.” He held out his free hand. “You got the size?”

Sela felt in her pocket for the scrap of newspaper. The spare had lain in it long enough to leave a rust print, right across the result of the cup final.

“I can do you a picture,” she said.""",
    },
]

request = json.loads(sys.stdin.read().splitlines()[-1])
assert request["viewpoint"]["pov"] == "Sela"
assert request["viewpoint"]["beats"][0]["action"] in (
    "Inspect the lock gearing", "Take the signal lamp to the landing")
print(REPLIES[request["scene"] - 1][request["stage"]])
