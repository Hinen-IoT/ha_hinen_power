## v1.2.0

Important update: This release standardizes OAuth2 authentication and migrates config entries, entity unique IDs and device identifiers to account-based identifiers. Back up Home Assistant before upgrading; legacy credentials require reauthentication and the configuration entry is migrated to version 2. See "Upgrade from 1.1.x" in the README for backup and rollback steps.

### Added

- Add a local frontend build pipeline (esbuild) for the Lovelace cards
- Add CI checks for remote imports and stale card bundles

### Changed

- Standardize OAuth2 authentication with application credentials, external callback and region selection
- Migrate config entries, entity unique IDs and device identifiers to account-based identifiers; existing entity IDs are preserved (config entry version 1 to 2)
- Bundle the lit dependency into the Lovelace cards so they load only from the local Home Assistant instance
- Create entities only for properties reported by each device
- Keep device selection in setup and options; require at least one device, preselect existing choices and reload the entry when options change
- Existing entries without a device selection keep including all devices until the selection is updated

### Fixed

- Register Hinen devices as devices instead of services
- Stop creating inverter-only entities on devices such as the Shelly Smart Meter
- Replace the deprecated `ATTR_SERIAL_NUMBER` constant from `homeassistant.const`
- Correct documentation links and contributing instructions
- Remove Hinen devices that are no longer present in the account from the device registry
- Replace removed Home Assistant frontend components in the Lovelace cards so numeric fields and save buttons render on current Home Assistant versions

## v1.1.2

### Added

- Add brand assets (icon/logo) for HACS

### Fixed

- Add `http` to manifest dependencies to satisfy hassfest validation

## v1.1.1

Important update: Time-period and power protection configuration migrated from entity-based controls to custom Lovelace cards with dedicated services

### Added

- Add custom Lovelace card: hinen-period-card for charge/discharge period configuration
- Add custom Lovelace card: hinen-power-protection-card for power protection mode configuration
- Add services: set_period_times2 and set_power_protection_mode_time_period
- Add Battery Settable Min SOC Level sensor
- Add Battery Charge Max SOC number entity
- Add PeriodConfiguration and PowerProtectionModeConfiguration helper sensors

### Changed

- Refactor time-period and power protection configuration from entity-based controls to custom cards + services
- Implement dynamic SOC validation based on device specifications
- Add cross-entity validation: discharge min SOC must be less than or equal to charge max SOC
- Update README and Chinese documentation with card installation and configuration

### Removed

- Remove switch.py platform (PlatformSwitchEntity)
- Remove time.py platform (PlatformTimeEntity)
- Remove per-period number entities

## v1.1.0

Important update: Default credentials removed; integration requires applying for Client ID/Client Secret (see README for details)

### Added

- Add Client ID and Client Secret to config flow
- Add VPP Company
- Add Power protection

### Changed

- Update Readme documentation
- Require hinen-open-api==1.0.3
- Optimization time display

## v1.0.1

### Added

- New power sensors: generation power, total load power, battery power, grid total power
- Battery state of charge sensor: Total Battery SoC

### Changed

- Abstract the common part requests into PyPi
- Related document modifications

### Fixed

## v1.0.0

### Added

- First version

### Changed

### Fixed
