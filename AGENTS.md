# Hinen Power Integration - Project Knowledge Base

**Project**: Home Assistant Custom Integration for Hinen IoT Power Devices  
**Language**: Python, JavaScript (Lovelace cards)  
**Framework**: Home Assistant  
**Style**: [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html)  
**Version**: 1.2.0

## OVERVIEW

Official Home Assistant custom integration for Hinen IoT smart power devices. Supports battery management systems with multiple working modes, time-period controls, and real-time power monitoring.

**Key Features**:
- OAuth2 authentication with Hinen Cloud API
- Multi-platform support: Sensor, Select, Number
- 6 working modes: self-consumption, battery priority, grid priority, time period, power keeping, custom
- 20 charge/discharge periods and 6 power protection periods, configurable via services and Lovelace cards
- Real-time power monitoring (generation, load, battery, grid)
- Locally bundled Lovelace cards (no runtime CDN dependencies)
- Device selection whitelist during setup and in integration options

## STRUCTURE

```
.
├── custom_components/hinen_power/      # Integration source
│   ├── __init__.py                     # Entry point, OAuth setup, static path
│   ├── manifest.json                   # Integration metadata
│   ├── config_flow.py                  # Configuration UI flow
│   ├── auth_config.py                  # OAuth2 token management
│   ├── application_credentials.py      # HA credentials integration
│   ├── coordinator.py                  # Data update coordinator, runtime data
│   ├── entity.py                       # Base entity class
│   ├── const.py                        # Constants, property mappings
│   ├── sensor.py                       # Sensors + period/protection helper sensors
│   ├── number.py                       # Number entities
│   ├── select.py                       # Working mode selector
│   ├── services.py                     # Period services and validation
│   ├── services.yaml                   # Service schemas
│   ├── utils.py                        # Shared helpers
│   ├── quality_scale.yaml              # HA quality scale status
│   ├── strings.json                    # Base UI strings
│   ├── translations/                   # en.json, zh-Hans.json
│   ├── brand/                          # Brand assets
│   └── www/                            # Built card bundles (generated, do not edit)
├── frontend/                           # Lovelace card sources
│   ├── hinen-period-card.js
│   └── hinen-power-protection-card.js
├── tests/components/hinen_power/       # HA test suite
├── build.mjs                           # esbuild script for card bundles
├── package.json / package-lock.json    # Frontend build dependencies
├── pyproject.toml                      # ruff and coverage configuration
├── requirements-test.txt               # Test/lint dependencies
├── pytest.ini                          # pytest configuration
├── .github/workflows/                  # CI/CD
│   ├── validate.yaml                   # hassfest, HACS, lint, frontend, tests, setup
│   └── release.yaml                    # Auto-release on tag
├── doc/                                # Chinese documentation
├── install.sh                          # Installation script
├── hacs.json                           # HACS metadata
├── CONTRIBUTING.md                     # Contribution guide (English)
└── .pylintrc                           # Google style linting
```

## WHERE TO LOOK

| Task | Location | Notes |
|------|----------|-------|
| Add new entity type | `sensor.py`, `number.py`, `select.py` | Follow platform pattern |
| OAuth/Auth changes | `auth_config.py`, `__init__.py` | Uses HA's OAuth2 flow |
| New device properties | `const.py` → platform files | Map API names in PROPERTIES |
| UI strings | `strings.json`, `translations/*.json` | English and Chinese |
| Config flow | `config_flow.py` | OAuth2 redirect handling, device selection |
| Device selection | `config_flow.py`, `coordinator.py` | Whitelist in `entry.options["devices"]`; missing option includes all devices |
| Data updates | `coordinator.py` | Cloud polling pattern |
| Period services | `services.py`, `services.yaml` | `set_period_times2`, `set_power_protection_mode_time_period` |
| Lovelace cards | `frontend/` (source), `www/` (built) | Never edit `www/` directly; run `npm run build` |
| Tests | `tests/components/hinen_power/` | pytest + pytest-homeassistant-custom-component |

## CODE MAP

**Core Classes**:

| Class | File | Purpose |
|-------|------|---------|
| `HinenDataUpdateCoordinator` | `coordinator.py` | Manages API polling, device data cache |
| `HinenOptionsFlow` | `config_flow.py` | Updates the selected device whitelist |
| `HinenPowerRuntimeData` | `coordinator.py` | Runtime data (coordinator + auth) |
| `HinenDeviceEntity` | `entity.py` | Base entity with device info |
| `AsyncConfigEntryAuth` | `auth_config.py` | OAuth2 token refresh |
| `HinenWorkModeSelect` | `select.py` | Working mode selector entity |

**Platform Entry Points**:
- `async_setup_entry` in each platform file
- Registers entities via `async_add_entities`
- `PLATFORMS = [NUMBER, SELECT, SENSOR]`

## CONVENTIONS

### Code Style

The project follows the [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html): Google-style docstrings, `snake_case` functions/variables, `PascalCase` classes, `UPPER_SNAKE_CASE` constants, grouped imports, and 4-space indentation.

"Google Style" is the convention baseline. CI enforcement uses:

- `ruff check` and `ruff format --check` (`pyproject.toml`: Python 3.13, line length 88, rules `E,F,W,I,UP,B`)
- `pylint` with `.pylintrc`

Note: the enforced line length is 88, not the 80-character recommendation in the Google guide.

### Import Order
1. `__future__` annotations
2. Third-party (`hinen_open_api`)
3. `homeassistant.*` imports
4. Relative imports (`.const`, `.coordinator`)

### Naming
- **Constants**: `UPPER_SNAKE_CASE` in `const.py`
- **Classes**: `PascalCase`
- **Functions/Methods**: `snake_case`
- **Private**: `_leading_underscore`

### Entity Pattern
```python
class HinenSensor(HinenDeviceEntity, SensorEntity):
    """Sensor for Hinen device."""

    def __init__(self, coordinator, api, description, device_id):
        super().__init__(coordinator, api, description, device_id)
        # Set entity-specific attributes

    @property
    def native_value(self):
        return self.coordinator.data[self._device_id].get(self.entity_description.key)
```

### Property Mapping
- API uses PascalCase: `"WorkModeSetting"`, `"GenerationPower"`
- Constants use snake_case mapped in `PROPERTIES` dict in `const.py`

## ANTI-PATTERNS

**DO NOT**:
- Hardcode API endpoints - use `hinen-open-api` library
- Skip OAuth2 flow - must use HA's `AbstractOAuth2Implementation`
- Block in async methods - always use `await`
- Modify manifest without version bump
- Skip translations for new entities
- Edit `custom_components/hinen_power/www/*.js` directly - they are generated bundles
- Import frontend dependencies from a CDN - bundle them locally

**NEVER**:
- Import from `homeassistant.core` directly - use typed imports
- Use f-strings for translations - use string keys
- Commit `__pycache__` or `.pyc` files

## COMMANDS

```bash
# Install to HA config
./install.sh /path/to/homeassistant/config

# Python dependencies
pip install -r requirements-test.txt

# Lint
ruff check custom_components/hinen_power tests
ruff format --check custom_components/hinen_power tests
pylint custom_components/hinen_power/ --rcfile=.pylintrc

# Tests (coverage must stay >= 95%)
pytest tests/components/hinen_power -q --cov=custom_components/hinen_power

# Frontend cards
npm ci
npm run build   # rebuild custom_components/hinen_power/www/ from frontend/
npm run check   # verify committed bundles are up to date

# Local HA test (requires HA installed)
hass -c /path/to/test_config

# Git workflow
git checkout -b feature/name
# ... changes ...
git commit -m "feat: add new sensor"
git push origin feature/name
```

### Commit Format
```
type: subject

body

footer
```
Types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `chore`, `revert`

## VALIDATION

CI runs on push/PR to `main`:
- **hassfest**: Home Assistant official validation
- **HACS**: Community store validation
- **lint**: `ruff check`, `ruff format --check`, `pylint`
- **frontend**: `npm ci`, rejects remote imports in `frontend/`, verifies committed `www/` bundles
- **tests**: `pytest` with coverage
- **setup**: Tests install script + HA startup

Release creates `hinen_power.zip` from `custom_components/hinen_power/`, including the built card bundles.

## NOTES

- **HA Version**: Requires Core >= 2025.8.1
- **Quality Scale**: Bronze
- **IoT Class**: Cloud polling
- **External API**: `hinen-open-api==1.0.3`
- **Tests**: `tests/components/hinen_power/`, coverage must stay >= 95%
- **Lint**: ruff + pylint in CI; no pre-commit hooks
- **Bilingual**: `strings.json` plus `translations/en.json` and `zh-Hans.json`
- **Frontend**: sources in `frontend/`, built bundles in `www/`; no CDN imports allowed

## WORKING MODES

| Mode | Value | Key Constants |
|------|-------|---------------|
| None | 0 | `WORK_MODE_NONE` |
| Self Consumption | 10 | `WORK_MODE_SELF_CONSUMPTION` |
| Battery Priority | 11 | `WORK_MODE_BATTERY_PRIORITY` |
| Grid Priority | 12 | `WORK_MODE_GRID_PRIORITY` |
| Time Period | 13 | `WORK_MODE_TIME_PERIOD` |
| Power Keeping | 14 | `WORK_MODE_POWER_KEEPING` |
| Custom | 15 | `WORK_MODE_CUSTOM` |
