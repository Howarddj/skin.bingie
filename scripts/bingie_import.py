# -*- coding: utf-8 -*-
"""
Bingie: import a menu layout / skin backup for Skin Shortcuts v3.

Run from the skin with RunScript(special://skin/scripts/bingie_import.py).

Instead of overwriting the whole Skin Shortcuts userdata file, the menus found
in the import are merged into the existing <skin>.userdata.json: each menu the
user picks replaces only that menu's entry, everything else is left alone.

Accepted imports (.zip, .json or .xml):
  - v3: <skin>.userdata.json (anywhere in the zip, or picked directly)
  - v2: <skin>-<menu>.DATA.xml files (converted against shortcuts/menus.xml)
  - Skin Helper Backup zips: guisettings.txt, custom_images/, themes/ and the
    skinshortcuts/ folder are all handled; skin settings are optional.
"""

import ast
import hashlib
import io
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

try:
    import xbmc
    import xbmcgui
    import xbmcvfs
    IN_KODI = True
except ImportError:  # unit tests outside Kodi
    IN_KODI = False

CUSTOM_RE = re.compile(r"custom-[0-9a-f]{8}")
LOCALIZE_RE = re.compile(r"^(?:\$LOCALIZE\[(\d+)\]|::LOCAL::(\d+)|(\d+))$")
V2_NAME_RE = re.compile(r"^(skin\.[A-Za-z0-9.]+?)[-_](.+)$")
SKIP_ASSETS = (".json", ".DATA.xml", ".hashes", ".properties", ".tmp", ".bak")

# English fallbacks for the strings in language/*/strings.po (ids 31650+)
STRINGS = {
    31650: "Import menu layout",
    31651: "Choose a menu layout or skin backup",
    31652: "Choose what to import",
    31653: "Nothing to import was found in that file.",
    31654: "Skin settings",
    31655: "View selections",
    31656: "Import finished",
    31657: "Imported: %s",
    31658: "Skipped (not in this skin): %s",
    31659: "Could not read that file.",
    31660: "Main menu",
    31661: "submenu",
    31662: "Power menu",
    31663: "Search menu",
    31664: "TMDb search menu",
    31665: "hub",
}


# --------------------------------------------------------------------------
# Skin menus.xml (the defaults the userdata diff is taken against)
# --------------------------------------------------------------------------

def _text(el, tag):
    return (el.findtext(tag) or "").strip()


def load_skin_menus(menus_xml_bytes):
    """Return {name: {"kind", "type", "items": [...], "label_of": {}}} for every menu/submenu."""
    root = ET.fromstring(menus_xml_bytes)
    menus = {}
    for el in root:
        if el.tag not in ("menu", "submenu"):
            continue
        items = []
        for it in el.findall("item"):
            actions = [a.text.strip() for a in it.findall("action")
                       if a.text and not a.get("condition") and a.get("when") is None]
            props = {p.get("name"): (p.text or "").strip() for p in it.findall("property")}
            items.append({
                "name": it.get("name"),
                "label": _text(it, "label"),
                "action": actions[0] if actions else "",
                "icon": _text(it, "icon"),
                "submenu": it.get("submenu"),
                "props": props,
            })
        menus[el.get("name")] = {"kind": el.tag, "type": el.get("type", ""), "items": items}
    return menus


def _linked_templates(skin_menus):
    return {i["submenu"] for m in skin_menus.values() if m["kind"] == "menu"
            for i in m["items"] if i["submenu"]}


# --------------------------------------------------------------------------
# v2 .DATA.xml -> v3 userdata diff
# --------------------------------------------------------------------------

def _norm_label(label):
    m = LOCALIZE_RE.match(label or "")
    return next(g for g in m.groups() if g) if m else (label or "")


def _new_name(label, action, taken):
    base = "user-" + hashlib.md5((label + "|" + action).encode("utf-8")).hexdigest()[:8]
    name, n = base, 2
    while name in taken:
        name, n = "%s-%d" % (base, n), n + 1
    taken.add(name)
    return name


def convert_v2_menu(shortcuts_xml, base_items, widget_menu):
    """Diff one v2 menu against its v3 default items.

    Returns (menu_diff, labelid_map) where labelid_map maps each v2 labelID /
    defaultID to the v3 item name it became (used to place v2 submenus).
    """
    root = ET.fromstring(shortcuts_xml)
    shortcuts = root.findall("shortcut")
    unused = list(base_items)
    taken = {b["name"] for b in base_items}
    items, labelid_map = [], {}

    def take(pred):
        for b in unused:
            if pred(b):
                unused.remove(b)
                return b
        return None

    for pos, s in enumerate(shortcuts):
        label, action, icon = _text(s, "label"), _text(s, "action"), _text(s, "icon")
        default_id, label_id = _text(s, "defaultID"), _text(s, "labelID")
        base = None
        if action:
            base = take(lambda b: b["action"] == action or b["props"].get("widgetPath") == action)
        if base is None and default_id:
            base = take(lambda b: b["name"] == default_id)

        if base is None:
            entry = {"name": _new_name(label, action, taken), "label": label,
                     "actions": [] if widget_menu else ([{"action": action}] if action else []),
                     "icon": icon or "DefaultShortcut.png", "is_new": True}
            if widget_menu and action:
                entry["properties"] = {"widgetPath": action}
            if _text(s, "visible"):
                entry["visible"] = _text(s, "visible")
        else:
            entry = {"name": base["name"]}
            if label and _norm_label(label) != _norm_label(base["label"]):
                entry["label"] = label
            if action:
                if widget_menu or "widgetPath" in base["props"]:
                    if action != base["props"].get("widgetPath"):
                        entry["properties"] = {"widgetPath": action}
                elif action != base["action"]:
                    entry["actions"] = [{"action": action}]
            if icon and icon != base["icon"]:
                entry["icon"] = icon
        if _text(s, "disabled").lower() == "true":
            entry["disabled"] = True
        entry["position"] = pos
        items.append(entry)
        for key in (label_id, default_id):
            if key:
                labelid_map.setdefault(key, entry["name"])

    diff = {"items": items}
    removed = [b["name"] for b in unused]
    if removed:
        diff["removed"] = removed
    return diff, labelid_map


def _v2_group(filename):
    name = os.path.basename(filename)[: -len(".DATA.xml")]
    m = V2_NAME_RE.match(name)
    return m.group(2) if m else name


def _best_content_match(shortcuts_xml, skin_menus, used):
    """For a v2 group with no name match, find the v3 menu whose defaults share its actions/paths."""
    actions = {_text(s, "action") for s in ET.fromstring(shortcuts_xml).findall("shortcut")} - {""}
    best, score = None, 0.0
    for name, m in skin_menus.items():
        if name in used or not m["items"]:
            continue
        paths = {i["action"] for i in m["items"]} | {i["props"].get("widgetPath", "") for i in m["items"]}
        hit = len(actions & paths) / float(max(len(actions), 1))
        if hit > score:
            best, score = name, hit
    return best if score >= 0.5 else None


def convert_v2_files(v2_files, skin_menus):
    """v2_files: {filename: bytes}. Returns ({menu_key: diff}, [skipped groups])."""
    groups = {_v2_group(f): data for f, data in v2_files.items()}
    linked = _linked_templates(skin_menus)
    root_menus = {n for n, m in skin_menus.items() if m["kind"] == "menu"}
    out, skipped, used = {}, [], set()
    main_map = {}

    # main menu first, so its submenus can be placed under the right item
    order = sorted(groups, key=lambda g: (g != "mainmenu", g))
    main_items = {i["name"]: i for i in skin_menus.get("mainmenu", {}).get("items", [])}
    for group in order:
        data = groups[group]
        if group in root_menus:
            key, base_menu = group, skin_menus[group]
        elif group in main_map or group in main_items:
            item_name = main_map.get(group, group)
            key = "mainmenu/" + item_name
            tmpl = (main_items.get(item_name) or {}).get("submenu")
            base_menu = skin_menus.get(tmpl) if tmpl else None
        elif group in skin_menus and group not in linked:
            key, base_menu = group, skin_menus[group]
        else:
            match = _best_content_match(data, skin_menus, used | linked)
            if not match:
                skipped.append(group)
                continue
            key, base_menu = match, skin_menus[match]
        base_items = base_menu["items"] if base_menu else []
        widget_menu = bool(base_menu and base_menu["type"] == "widgets")
        diff, labelid_map = convert_v2_menu(data, base_items, widget_menu)
        if group == "mainmenu":
            main_map = labelid_map
        out[key] = diff
        used.add(key)
    return out, skipped


# --------------------------------------------------------------------------
# Reading the import and merging it into userdata
# --------------------------------------------------------------------------

def read_import(path_bytes, filename):
    """Collect what the import contains. Returns a dict of found parts."""
    found = {"v3": [], "v2": {}, "settings": None, "assets": {}, "skin_files": {}}

    def classify(name, data):
        base = os.path.basename(name)
        parts = name.replace("\\", "/").split("/")
        if not base:
            return
        if base.endswith(".userdata.json"):
            found["v3"].append(json.loads(data.decode("utf-8")))
        elif base.endswith(".DATA.xml"):
            found["v2"][base] = data
        elif base == "guisettings.txt":
            found["settings"] = ast.literal_eval(data.decode("utf-8"))
        elif len(parts) > 1 and parts[-2] in ("custom_images", "themes"):
            found["skin_files"][parts[-2] + "/" + base] = data
        elif len(parts) > 1 and parts[-2] == "skinshortcuts" and not base.endswith(SKIP_ASSETS):
            found["assets"][base] = data

    if filename.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(path_bytes)) as z:
            for info in z.infolist():
                if not info.is_dir():
                    classify(info.filename, z.read(info))
    else:
        name = os.path.basename(filename)
        if name.lower().endswith(".json") and not name.endswith(".userdata.json"):
            name += ".userdata.json"
        classify(name, path_bytes)
    return found


def collect_menus(found, skin_menus):
    """Merge every menu in the import into one {key: diff} plus views. Later files win."""
    menus, views = {}, {}
    for data in found["v3"]:
        menus.update(data.get("menus", {}))
        for src, sel in data.get("views", {}).items():
            views.setdefault(src, {}).update(sel)
    skipped = []
    if found["v2"]:
        converted, skipped = convert_v2_files(found["v2"], skin_menus)
        for key, diff in converted.items():
            menus.setdefault(key, diff)  # a v3 file in the same import takes priority
    return menus, views, skipped


def referenced_custom(menus, keys):
    """Custom widget menus (custom-xxxxxxxx) the given menus point at, followed recursively."""
    out, todo = set(), list(keys)
    while todo:
        diff = menus.get(todo.pop(), {})
        for item in diff.get("items", []):
            for value in (item.get("properties") or {}).values():
                for ref in CUSTOM_RE.findall(str(value)):
                    if ref in menus and ref not in out:
                        out.add(ref)
                        todo.append(ref)
    return out


def merge_userdata(current, imported_menus, selected_keys, imported_views=None):
    """Return a new userdata dict: selected menus replace their entries, the rest is kept."""
    result = {"menus": dict(current.get("menus", {})), "views": dict(current.get("views", {}))}
    keys = set(selected_keys)
    keys |= referenced_custom(imported_menus, keys)
    for key in keys:
        result["menus"][key] = imported_menus[key]
    for src, sel in (imported_views or {}).items():
        merged = dict(result["views"].get(src, {}))
        merged.update(sel)
        result["views"][src] = merged
    for extra in current:
        if extra not in result:
            result[extra] = current[extra]
    return result, sorted(keys)


def selectable_keys(menus):
    """Menus offered in the picker: everything except custom widget lists (they follow their menu)."""
    def sort_key(k):
        root = k.split("/")[0]
        return (root != "mainmenu", root, "/" in k, k)
    return sorted((k for k in menus if not CUSTOM_RE.fullmatch(k)), key=sort_key)


# --------------------------------------------------------------------------
# Kodi side
# --------------------------------------------------------------------------

def _s(sid):
    if IN_KODI:
        text = xbmc.getLocalizedString(sid)
        if text:
            return text
    return STRINGS[sid]


def _resolve(label):
    m = LOCALIZE_RE.match(label or "")
    if m and IN_KODI:
        text = xbmc.getLocalizedString(int(next(g for g in m.groups() if g)))
        if text:
            return text
    if label and label.startswith("$"):
        return ""
    return label or ""


def menu_title(key, skin_menus, imported_menus):
    names = {"mainmenu": _s(31660), "powermenu": _s(31662),
             "searchmenu": _s(31663), "tmdbsearchmenu": _s(31664)}
    root, _, item = key.partition("/")
    if item:
        label = ""
        for src in (imported_menus.get(root, {}).get("items", []),
                    skin_menus.get(root, {}).get("items", [])):
            for it in src:
                if it.get("name") == item and it.get("label"):
                    label = _resolve(it["label"])
                    break
            if label:
                break
        return "%s > %s %s" % (names.get(root, root), label or item, _s(31661))
    if root in names:
        return names[root]
    if root.endswith("hub"):
        return "%s %s" % (root[:-3].capitalize(), _s(31665))
    return root


def _read_bytes(path):
    f = xbmcvfs.File(path)
    try:
        return bytes(f.readBytes())
    finally:
        f.close()


def _write_bytes(path, data):
    f = xbmcvfs.File(path, "w")
    try:
        f.write(bytearray(data))
    finally:
        f.close()


def restore_skin_settings(settings):
    for entry in settings:
        kind, setting, value = entry[0], entry[1], entry[2]
        if kind == "string":
            xbmc.executebuiltin("Skin.SetString(%s,%s)" % (setting, value) if value
                                else "Skin.Reset(%s)" % setting)
        elif kind == "bool":
            xbmc.executebuiltin("Skin.SetBool(%s)" % setting if value == "true"
                                else "Skin.Reset(%s)" % setting)
        xbmc.sleep(20)


def main():
    dialog = xbmcgui.Dialog()
    skin = xbmc.getSkinDir()
    filename = dialog.browse(1, _s(31651), "files", ".zip|.json|.xml")
    if not filename:
        return
    try:
        found = read_import(_read_bytes(filename), filename)
        skin_menus = load_skin_menus(_read_bytes("special://skin/shortcuts/menus.xml"))
        menus, views, skipped = collect_menus(found, skin_menus)
    except Exception as exc:  # noqa: BLE001 - report any bad file to the user
        xbmc.log("Bingie import: failed to read %s: %r" % (filename, exc), xbmc.LOGERROR)
        dialog.ok(_s(31650), _s(31659))
        return

    keys = selectable_keys(menus)
    options, actions = [], []
    for key in keys:
        options.append(menu_title(key, skin_menus, menus))
        actions.append(("menu", key))
    if views:
        options.append(_s(31655))
        actions.append(("views", None))
    if found["settings"] is not None:
        options.append(_s(31654))
        actions.append(("settings", None))
    if not options:
        dialog.ok(_s(31650), _s(31653) + ("\n" + _s(31658) % ", ".join(skipped) if skipped else ""))
        return

    picked = dialog.multiselect(_s(31652), options, preselect=list(range(len(options))))
    if not picked:
        return
    chosen = [actions[i] for i in picked]
    chosen_menus = [k for kind, k in chosen if kind == "menu"]
    chosen_views = views if any(kind == "views" for kind, _ in chosen) else None
    done = [options[i] for i in picked]

    if any(kind == "settings" for kind, _ in chosen):
        restore_skin_settings(found["settings"])
        for rel, data in found["skin_files"].items():
            _write_bytes("special://profile/addon_data/%s/%s" % (skin, rel), data)

    if chosen_menus or chosen_views:
        folder = "special://profile/addon_data/script.skinshortcuts/"
        if not xbmcvfs.exists(folder):
            xbmcvfs.mkdirs(folder)
        target = folder + skin + ".userdata.json"
        current = {}
        if xbmcvfs.exists(target):
            raw = _read_bytes(target)
            _write_bytes(target + ".pre-import", raw)  # one-step undo
            try:
                current = json.loads(raw.decode("utf-8"))
            except ValueError:
                current = {}
        merged, _ = merge_userdata(current, menus, chosen_menus, chosen_views)
        _write_bytes(target, json.dumps(merged, indent=2, ensure_ascii=False).encode("utf-8"))
        for name, data in found["assets"].items():  # icons/thumbs shipped in old backups
            _write_bytes(folder + name, data)

    message = _s(31657) % ", ".join(done)
    if skipped:
        message += "\n" + _s(31658) % ", ".join(skipped)
    dialog.ok(_s(31656), message)

    if chosen_menus or chosen_views:
        # the userdata hash changed, so buildxml rebuilds and reloads the skin itself
        xbmc.executebuiltin("RunScript(script.skinshortcuts,type=buildxml)")
    else:
        xbmc.executebuiltin("ReloadSkin()")


if __name__ == "__main__" and IN_KODI:
    main()
