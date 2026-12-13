# Security policy

PICdemo01 is a teaching demonstrator: a simulated design that has not been fabricated.
Its security surface is small, but reports are welcome.

## What is in scope

- The controller firmware (`firmware/`), in particular the command parser on the USB and
  serial ports, and anything that could drive a laser, amplifier or cooler current beyond
  its limit or defeat the fault shut-off.
- The network port (controller rev B, and the digital twin's copy of it): it
  has no password and no encryption by design, and is meant for a bench network. In scope is anything that lets
  a network client start or set outputs without the NET jumper, or keep them on after the connection that set
  them has gone silent. Known and not in scope: with the jumper fitted, any client on the network can take
  control, and one client can occupy the single connection.
- The PC tool `tools/picdemo.py`.
- The CI workflow (`.github/workflows/`).

The simulation and generator scripts run only on your own machine with your own inputs;
problems there are ordinary bugs, so please open an issue.

## Supported versions

Only the latest release and the `main` branch are maintained.

## Reporting a vulnerability

Please report privately through GitHub: on the repository's **Security** tab, choose
**Report a vulnerability**. Do not open a public issue for a security problem.

Say what is affected, how to reproduce it and what the effect is. You can expect a first
answer within two weeks. Fixes are released as a new version and noted in `CHANGELOG.md`;
you will be credited unless you prefer not to be.

## Hardware safety

The design drives laser diodes and a thermo-electric cooler. Nothing here is certified;
the user guide's evaluation notice applies (`docs/user_guide.md`).
