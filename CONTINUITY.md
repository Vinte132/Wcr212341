# Who heard, who lied and what is still open

These checks read declared events. They cannot see anything the prose does and the events leave out.

## Overhearing

Everyone in the same place can hear a spoken fact. So can anyone whose `hears` list includes that place, set in their profile or gained during an event. People who are present when someone gains hearing learn about it.

```json
{"time": 7, "actor": "Nell", "at": "kitchen", "action": "Admit the plan", "tells": "Ruth", "fact": "Nell is leaving"}
```

| Field | Meaning |
| --- | --- |
| `heard_by` | these people overheard it and now know |
| `missed_by` | they were close enough and did not catch it |
| `aloud` | said openly, so everyone in reach knows |

- **RF-22** someone was close enough and the event does not say whether they heard.
- **RF-23** the speaker knew a person elsewhere could hear and said it anyway. Rewrite it, or use `aloud` if it is deliberate.

Hearing lasts until the story ends. It names places, so it does not weaken with distance.

## Lies and mistakes

| Field | Meaning |
| --- | --- |
| `lie` | the speaker says something they do not believe |
| `sees_through` | listeners who were not fooled. They learn that it was a lie |
| `assumes` | the actor reaches a false conclusion alone |
| `corrects` | false beliefs that end here, for the listeners, or for the actor when nobody speaks |

Someone misled can act on the false fact and pass it on honestly. Each belief keeps its source. **RF-24** notes when a person acts on one. That is often what the story wants, so read it as a reminder of who still has to find out.

`preview`, `check`, `finish` and `resume` list `mistaken`: who is wrong, about what and why. Writer prompts never say that the viewpoint character is wrong or that someone else was listening.

## Threads in a serial

`threads` at the top of a chapter file opens new ones. A scene lists `threads` it touches and `settles` for the ones it ends.

```json
{"series": "Estuary", "title": "Low Water", "threads": ["Who took the lamp?"],
 "scenes": [{"threads": ["Who took the lamp?"], "settles": ["Replace the spare"], "scenario": {}}]}
```

A thread stays open until a scene settles it. Leaving it out of the list does nothing. `check` and `finish` report `open_threads`, plus `overdue` for any that no scene has touched for two chapters. Change that with `remind_after`.

Older continuity files still load. Their threads count as open, so settle finished ones in your next chapter.

## Dialogue

RF-01 and RF-02 now judge narration only. People often speak in short lines. The other checks still read everything.
