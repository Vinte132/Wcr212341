# s&box engine test

Builds Facepunch's public s&box engine on a GitHub runner, then has pretend players call a made-up ride over the engine's real networking. There is no game window and no picture. No addon code is stored here.

- `DemoRide.cs`: the made-up ride and its owner-first rule
- `DemoRideTests.cs`: the pretend players
- `.github/workflows/sbox-engine-test.yml`: gets the engine, adds these two files to its network tests, builds and runs them

The engine version is pinned in the workflow, so a result only changes when something here changes. The build downloads Facepunch's prebuilt engine files, which are covered by the s&box EULA. They are not copied into this repository.

Runs on Linux in about seven minutes, nearly all of it building the engine. On Windows the engine built but the test program did not start, so Windows was dropped.
