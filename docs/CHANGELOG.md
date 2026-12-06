# Changelog

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Version 1.2.0 -- 2026-12-06

### Added

- Ability to save a default clock-output frequency: see new `persist` argument to
  {meth}`~.Metronomo.set_out_clk_freq`. The new frequency will be used at startup, and when
  {meth}`resetting clocks <.Metronomo.reset>` to their default configuration.

- Get the current output frequency with {meth}`~.Metronomo.get_out_clk_freq`.

### Changed

- {meth}`~.Metronomo.set_out_clk_freq` raises {exc}`ValueError` if the requested frequency is
  not positive, instead of rounding it to the nearest supported frequency.

- Require Python 3.11 or later.

### Fixed

- Improve alignment between SYNC outputs and clock outputs at all frequencies.

- Improve network security.

- The firmware updater accepts an uppercase answer (`Y` or `YES`) to its confirmation prompt;
  previously it was treated as "no".

- Remove a leftover debug message from the firmware updater's output.

- Small tweaks to documentation.

---

## Version 1.1.0 -- 2026-02-20

### Added

- Return frequency that is set by {meth}`.Metronomo.set_out_clk_freq`,
  {meth}`~.Metronomo.set_ref_external` and {meth}`~.Metronomo.set_ref_internal`

### Changed

- Use gRPC framework

---

## Version 1.0.1 -- 2024-03-27

### Fixed

- Skip version check during update.

---

## Version 1.0.0 -- 2024-02-23

Initial release.
