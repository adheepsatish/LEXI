# Local vision templates

The eight directories here contain original geometric artwork, each in full color and dimmed. They belong to the synthetic frame tests and the offline demo. Their shapes, palette and artwork were created for LEXI.

Real recognition uses local phone-specific crops captured in the ignored calibration directory. Run `python scripts/calibrate_screen.py --help` for the capture commands. Keep the scrcpy mirror visible and unobstructed at the calibrated position and size. Recalibrate after moving or resizing it. Android resolution, orientation and in-game UI layout must match the calibration.

The prerecorded PNGs in `tests/fixtures/vision/` depict a generated grid, not a phone recording. They exercise the same frame reader as MSS without distributing game screenshots.
