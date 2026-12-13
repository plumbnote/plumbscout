# PlumbScout desktop UI audit and redesign

PlumbScout moves to the shared Plumbnote design system (`plumbnote-common` 0.2.0, the same
package PlumbCenter uses). This page lists what the 1.2 window got wrong, what changed, and
where to see it. Every screenshot is in `docs/design/before` and `docs/design/after`. They are
made by `scripts/capture_design_screenshots.py` from the built-in demo catalogue, for every page
in both themes, at 1280x800 and at the minimum window size (960x640), plus the empty, error,
guide and command palette screens.

```sh
python scripts/capture_design_screenshots.py docs/design/after
```

| Before (1.2) | After |
|---|---|
| ![](design/before/diff-dark-1280x800.png) | ![](design/after/diff-dark-1280x800.png) |
| ![](design/before/scanner-light-1280x800.png) | ![](design/after/scanner-light-1280x800.png) |
| ![](design/before/empty-history-dark-1280x800.png) | ![](design/after/empty-history-dark-1280x800.png) |
| ![](design/before/error-scanner-dark-1280x800.png) | ![](design/after/error-scanner-dark-1280x800.png) |
| ![](design/before/guide-light.png) | ![](design/after/guide-light.png) |

## What was wrong

| # | Area | Finding |
|---|---|---|
| 1 | Chrome | A menu bar, a text toolbar and a tab bar stacked up 120 px before any content, and the toolbar repeated menu items with no clear primary action. |
| 2 | Type | System font at one size for everything; section names were plain labels, table headers bold gold. Title Case on every button ("Export Diff Markdown"). |
| 3 | Accent | Gold used as decoration: table headers, row numbers, checkbox fills, the selected tab. PlumbScout's tile in PlumbCenter's catalogue is pink, so the app and its tile did not match. |
| 4 | Status colour | Whole diff rows painted orange, green or red, so long tables read as a wall of colour. The alert line was bold coloured text set by an inline stylesheet. |
| 5 | Empty states | An empty Price Diff page showed zero counts over a blank table; an empty History showed two blank grids. Nothing said what to do next. |
| 6 | Errors | A failed scan only wrote to the activity log and the status bar. No way to retry from where the error was. |
| 7 | Loading | A running scan only disabled two buttons. |
| 8 | Layout | Scanner settings were six loose rows of label + field with uneven label widths. |
| 9 | Guide | The `?` guide was a plain list and text: the selected tour did not follow when a tour was started from code, Next was not the primary action, and the command line was run-on text. |
| 10 | Brand | No mark anywhere in the window. |
| 11 | Code | Seven inline `setStyleSheet` calls; 366 lines of PlumbScout-only QSS duplicated colours the other Plumb apps define differently. |

## What changed

- **Shared theme.** `plumbscout/ui/theme.py` is now a thin layer over
  `plumbnote_common.design.palette` and the shared stylesheet, like PlumbCenter's. It adds only
  what PlumbScout needs: menu bar, status bar, diff counts, the alert line and the guide list.
  Its public names (`apply_theme`, `resolve_theme_mode`, `status_color`) are unchanged.
- **Fonts.** The bundled Inter and JetBrains Mono load before the first widget. The stylesheet
  names one family; a test fails if any `font-family` lists more than one.
- **Navigation.** A 208 px sidebar (brand mark, the four pages with Lucide icons, then Guide,
  Commands and the theme switch) replaces the toolbar and the tab bar. Each page has a header
  with its title, one line on what it is for, *Open catalogue* and the primary *Run scan*.
  `window.tabs` is still the page stack, so every caller and test that switches pages works as before.
- **Accent.** Pink, from the catalogue tile: `#f9a8d4` on dark, `#be185d` on light. The tile's
  own `#db2777` is 4.3:1 on the light window colour, under WCAG AA, so light uses the next
  shade down. The accent now marks only the primary button, the current page, focus and
  checked boxes. **The founder can change it**: `ACCENTS` in `plumbscout/ui/theme.py`; set it
  to `None` per theme to fall back to the 1.x gold from `plumbnote_common.design.APP_ACCENTS`.
- **Status.** Only the Status column is coloured, with the shared success, warning and danger
  colours (AA on both themes). The alert line is a soft tint (success, warning or danger) set
  by a property, not an inline stylesheet. Counts use the subhead size.
- **Empty states.** Price diff ("No comparison yet") and History ("No snapshots yet") show the
  shared `EmptyState` until there is data; History's Compare and Export buttons stay disabled
  until there is something to compare or export.
- **Errors and loading.** A failed scan shows a danger `Banner` with *Retry* at the top of the
  Scanner page. It stays until the next scan starts. A `Spinner` runs next to the scan buttons while
  a scan is in flight.
- **Layout.** Scanner settings sit in two cards (Source, Options) with aligned form labels;
  Clear cache is a quiet destructive button at the far right. Section names use the shared
  section title style; tables drop the row-number column.
- **Buttons and copy.** One primary button per page (*Run extraction preview*, *Scan & save
  snapshot*, *Compare selected*, *Apply template*); sentence case for every menu item, button
  and table header. The guide, README and `docs/` use the new names.
- **Guide.** Tours on a sidebar-style list, the step title in the page-title size, the CLI
  equivalent in a code panel (hidden when a step has none), Back as a quiet button, Next as
  the primary one. Starting a tour from code now selects it in the list.
- **Themes.** Dark, light and System. System follows the OS while the app runs.
- **Brand mark.** The pink "Sc" tile from PlumbCenter's catalogue, drawn at 28 px.

## Not changed

- The menu bar stays: it is where desktop users look for Open, Save and Quit, and it carries
  the keyboard shortcuts.
- The Schema page keeps its splitter layout. At the minimum window size its HTML source box
  is short. Drag the splitter, or use a larger window.
- Diff exports (HTML, Markdown) keep their own report styling; they are documents, not UI.
