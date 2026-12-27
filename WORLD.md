# Worlds with linked systems

`world.py` gives the simulator real space. Places have a position and a size, travel takes distance divided by speed, and doors, rides, power and wind affect each other. Everything is standard library Python and runs offline.

```sh
python3 world.py check worlds/cloudyard
python3 world.py audit worlds/cloudyard
python3 world.py sweep worlds/cloudyard
python3 world.py audit worlds/cloudyard --change all
```

## Three separate parts

| File | Holds | Swap it to |
| --- | --- | --- |
| `world.json` | places, links, systems, controls, what-ifs, proposed changes | test another map |
| `brains.json` | walking speed, patience, map knowledge, habits | test another kind of person |
| `jobs.json` | who starts where, what they want and why | test another task |

Each step, the world says what a walker can see (`World.view`), the brain picks an action (`decide`), and the world says what happened. A brain never sees the true state of a system it is not standing near.

## How it joins the rest of the simulator

| Step | Command | Uses |
| --- | --- | --- |
| Find every way to get stuck | `audit` | every place and system state, with a failure at any moment |
| See how people cope | `sweep` | every brain, job, what-if and 20 starting moments |
| Look at one trip | `walk` | a trip log, plus a scene that `engine.py` has checked |
| Write it as a story | `packet` | the same packet as `workshop.py plan` |

`packet` goes straight into `workshop.py prompt`, `draft`, `preview` and `commit`, and `lab.py compare`. The first `--who` is the viewpoint. The writer gets that person's own events and the look of places they visited, and nothing about anyone else unless they were told.

```sh
mkdir -p private
python3 world.py packet worlds/cloudyard --who Tomas --who Rin --who Abe --whatif "the power fails" --delay 40 --db private/yard.sqlite > private/yard.json
python3 workshop.py prompt private/yard.json --db private/yard.sqlite
python3 workshop.py preview private/yard.json --db private/yard.sqlite --prose worlds/cloudyard/story-power.txt
```

## Systems

A system is a named set of states.

| Field | Meaning |
| --- | --- |
| `for`, `then` | a state that ends by itself, in seconds |
| `runs_while` | the timer only moves while other systems are in these states |
| `follows` | the state is forced by another system |
| `seen_from` | places where someone would notice it |
| `broken` | states that look wrong to a passer-by |

Links and controls take `needs`, such as `{"wind": ["calm", "rising"]}`. A control's `press` maps the current state to the next one, so a second press can undo the first. `labelled` means anyone would understand it. Without that, only brains with `fixes` will repair something broken.

A ride is a place with `moves` and a gate at each end. Its gates need the ride to be at that stop, so nobody can step off halfway.

## Cloudyard

An invented set of islands: a landing, a windy bridge, a hall with a lift to cellar rooms, and a ferry to a test yard. Power runs the lift, the ferry and the room door. **Every size, speed and patience value is a guess.** [Findings](worlds/cloudyard/notes.txt) · [Story from one run](worlds/cloudyard/story-power.txt)

## Limits

- `check` rejects overlapping places and links shorter than the gap they cross. It does not trace walls or line of sight. `sees` and `seen_from` are written by hand.
- `audit` assumes one determined person with unlimited time. It ignores crowding. "Stuck" means no sequence of steps gets them home.
- Someone already on a link finishes crossing even if it closes behind them.
- There is no sound. People in neighbouring places cannot hear each other.
- Walkers follow rules and do not prove how real people behave. Compare them with recorded trips before trusting the percentages.
- A trip log uses `t`, `who`, `what` and `place`, so a recorded trip in that shape can be read beside a simulated one. Nothing imports recordings yet.
- Keep private maps, add-on names and real recordings under `private/`.
