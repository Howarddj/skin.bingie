# Bingie -> Skin Shortcuts v3: stage 2 notes

UNTESTED in Kodi. Needs script.skinshortcuts 3.0.x. Existing user menus are NOT migrated (v3 rebuilds from shortcuts/*.xml).

## New / changed files
- shortcuts/menus.xml     semantic item names, hubs + home.widgets are widget menus (items carry widgetPath), defaults (mainmenu/powermenu), per-item widget-list subdialog (406), visible= on groupings
- shortcuts/templates.xml port of template.xml; control IDs keep the v2 numbering (widgets: mainIndex*10000+3002+n, hubs: n+6040/6050/6060/6070, search n+5040/7540, mylist 1520, something 1510)
- shortcuts/properties.xml replaces the script.bingie.toolbox pickers; property names are camelCase (widgetStyle, layout, widgetTags, widgetTarget, widgetSortBy, widgetSortOrder, widgetLimit)
- shortcuts/widgets.xml   ported widget-groupings
- 1080i/script-skinshortcuts.xml  groupname->menuname; removed 101,111,308,404,1301; toolbox buttons now mapped in properties.xml; 4311 -> built-in icon button 306; 309 = widget picker on widget menus
- 1080i/Includes.xml      IsMenuEntryActive / IsKnownMenuEntryPath compare Property(action) (v3 Property(path) is the bare path)
- 1080i/IncludesVariables.xml  dialog labels use <prop>Label; 404 hack (Action_SkinShortcuts_ContentType*) removed

## Simkl
Skin setting UseSimkl (Skin settings > menu section): hides Trakt-only UI (Trakt ratings, Trakt manager buttons, Trakt rating button, reviews) and swaps Trakt trending/popular lists for TMDb ones. Simkl itself only offers a scrobbler add-on (script.simkl), so there are no Simkl ratings or lists to show.

## Things to verify first
1. Home widgets / each hub render with the same control IDs.
2. Main menu click on the already-active entry (defaults "after" actions use $EXP[IsKnownMenuEntryPath]; v2 replaced the action, v3 runs it too).
3. Option lists in properties.xml were inferred from skin usage (toolbox source not available) - adjust values if the helper used others.
4. RebootToAndroid grouping shortcut now carries the two actions directly.
5. Dropped: v2 "submenu -> SetFocus(4444,0)" override, doNotShareMenu.
6. script.bingie.helper / script.bingie.widgets may still read v2 *.DATA.xml - check them.
7. Upstream XML errors (unescaped &, malformed comments, leading space before the XML declaration) fixed; every XML file now parses.
