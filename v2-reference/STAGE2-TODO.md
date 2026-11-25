# Bingie -> Skin Shortcuts v3: remaining work (stage 2)

Done (stage 1): addon.xml import (3.0.1), shortcuts/menus.xml (menus, submenus, groupings),
RunScript renames (group= -> menu=, buildxml params, type=widgets -> type=skinstring),
include renames (skinshortcuts-mainmenu-submenu, skinshortcuts-powermenu).

Not done:
1. shortcuts/templates.xml - port v2 template.xml (66 KB: widget3002, Widgets level 1, searchmenu,
   tmdbsearchmenu, moviehub, tvshowhub, newhub, musichub, customhub, mylisthub, somethinghub).
   Until it exists, skinshortcuts-template-* includes are undefined and the home/hub/search screens break.
   $SKINSHORTCUTS[x] -> $PROPERTY[x]; $PYTHON -> $MATH; <other> -> <template include=.. menu=..>;
   <submenu include=..> + <items insert=..> -> regular template + <template items=.. source=..>.
2. widgets.xml / backgrounds.xml / properties.xml (widgetStyle, widgetSortBy, widgetLimit, widgetTags, layout...)
   and button mappings; default widget lists (10000-1) need the v3 widget-menu form.
3. 1080i/script-skinshortcuts.xml - management dialog: remove 101-103, 111, 308, 404, 406-410;
   311 = restore deleted, 312 = reset item; add <subdialog> entries in menus.xml.
4. Rename widgetName->widgetLabel, backgroundName->backgroundLabel, groupname->menuname where referenced.
5. Check script.bingie.helper / widgets for reads of v2 DATA.xml or the renamed properties.
Original v2 files are kept here for reference; delete this folder before release.
