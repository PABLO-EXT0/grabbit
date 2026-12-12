# Handoff: redesign-android

Restyled the Android app to direction C (black/gold) from design/tokens.json.

- Theme.kt: dark+light palettes, GrabbitColors now theme-aware (composable getters via CompositionLocal), GrabbitTheme(mode).
- ThemeMode (AUTO/DARK/LIGHT) stored in the DataStore settings (key theme_mode), exposed in Settings > Appearance.
- Downloads: dense job rows, gold 6dp progress, status chips. Browser FAB: removed hard-coded leading spaces.
- Settings: grouped sections (Appearance/Downloads/System) plus search field filtering the cards by keyword.
- Window background follows system night mode (values/values-night colors.xml).

Decisions: no new deps; version not bumped. Not compiled locally (no Android SDK in the container); CI must build.
Added ui/ThemeTest.kt.
