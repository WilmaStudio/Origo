<div align="center">

<img src="docs/origo_poster.jpg" alt="Origo — Quick Origin Tools for Blender" width="560"/>

# Origo

**Quick Origin Tools for Blender**

Simple • Fast • Precise

![Version](https://img.shields.io/badge/version-2.0.0-orange)
![Blender](https://img.shields.io/badge/Blender-5.2_LTS-f79044)
![License](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)

[Download latest release](https://github.com/WilmaStudio/Origo/releases/latest) ·
[All releases](https://github.com/WilmaStudio/Origo/releases) ·
[Report an issue](https://github.com/WilmaStudio/Origo/issues)

</div>

---

## What is Origo?

**Origo** (formerly *Origin Studio*) is a free, open-source add-on that makes moving object origins and snapping the 3D cursor a one-click job. Everything lives in one sidebar tab — press **N** in the 3D viewport and open **Origo**.

| Panel | Mode | What it does |
|---|---|---|
| **Origin** | Object | Per-axis origin placement with World/Local space, plus quick presets |
| **3D Cursor** | Object + Edit | Big "Cursor to Selection" button, origin-to-selection in Edit Mode |
| **Drop to Surface** | Object | Drops selected objects onto the surface / ground below (shortcut: **V**) |
| **Randomize** | Object | Live, seeded, reproducible scattering of the selection |

## What's new in 2.0.0 — the icon set

In **version 2.0.0 the entire UI icon set was rebuilt from scratch**. Every button now uses
its own custom-drawn, color-coded icon — 38 icons shipped inside the package (axis pickers,
per-axis position buttons, quick presets, cursor tools, drop options and randomize controls,
plus a header icon for each panel). The old built-in Blender icons (arrows, dots, event keys)
are gone; each button is now recognizable at a glance by its shape **and** its color.

<img src="docs/origo-icons.png" alt="The rebuilt Origo icon set (38 icons)" width="620"/>

The code was also **fully reviewed and reworked** for this release: numpy-based world-space
evaluation, cleaner geometry helpers, segmented option buttons with the new icons, a new
**Shuffle** button and a refreshed About / Preferences page.

## Features

### Origin — Object Mode
- **World / Local** space toggle. World = the real top/bottom of the object in the scene; Local = follows the object's own rotation.
- **Three buttons per axis**, each with its own icon:
  - X: `Left / Center / Right`
  - Y: `Front / Center / Back`
  - Z: `Bottom / Middle / Top`
- The last pressed button **stays lit**, so you always know where the origin currently sits on each axis. The Quick presets light the matching buttons too.
- **Quick presets**: `Center`, `Ground` (bottom-center), `Top`, `Median`, `3D Cursor`, `World 0,0,0`.
- Only the clicked axis moves — the other two keep their position.
- Runs on **all selected objects** at once.
- Visual-safe: geometry never jumps, direct children keep their place, multi-user data is compensated automatically.
- Works with Mesh, Curve, Surface and Text objects (modifiers are evaluated).

### 3D Cursor — Object & Edit Mode
- One **big "Cursor to Selection" button** — easy to hit.
- Choose what the cursor targets: **Median / Bounds / Active** (segmented icon buttons).
- **Origin to Selection** in Edit Mode: set the origin to the selected vertices / edges / faces and stay in Edit Mode.
- `Cursor to World Center` for a quick reset.

### Drop to Surface — Object Mode
- **Drop (V)**: lands the selected objects on the surface below them (BVH ray-casting against the visible geometry).
- **Surface / Ground** modes: *Surface* = land on real objects below; *Ground* = land on a flat plane at a chosen world Z.
- **More Options** — kept deliberately minimal:
  - **Only on** — restrict landing to one specific object.
  - **Contact** — `Mesh Contact` (accurate), `Bounding Box` (fast) or `Origin`.
- Extras: **Align to Surface Normal**, **Collide with Selection** (stack objects on each other), hotkey **V**.

### Randomize — live, seeded, reproducible
- Just change the **Seed** number and watch the selected objects re-scatter **live** — no "apply" step, no accumulation.
- Toggles: **Location / Rotation / Scale** — only the enabled ones are randomized.
- Same seed → same result, every time (deterministic per object).
- **Shuffle** picks the next seed for you; **Reset** restores the exact transforms from before randomizing.

## Installation

### Origo 2.0 — Extension ZIP (Blender 5.2+)
1. Download `Origo-2.0.0.zip` from the [latest release](https://github.com/WilmaStudio/Origo/releases/latest). Do **not** unzip it.
2. In Blender: `Edit ▸ Preferences ▸ Get Extensions`.
3. Open the arrow menu next to the search box and pick **Install from Disk** — or simply drag & drop the ZIP onto the Blender window.
4. Press **N** in the 3D viewport and open the **Origo** tab.

### Origin Studio 1.0 — legacy `.py` (Blender 4.2 – 4.5)
1. Download [`legacy/origin_studio.py`](legacy/origin_studio.py) (or the v1.0.0 release asset).
2. In Blender: `Edit ▸ Preferences ▸ Add-ons ▸` arrow menu `▸ Install Legacy Add-on…`.
3. Enable **Origin Studio**.

> ⚠️ Legacy add-on installation was **removed in Blender 5.x**. On 5.2 use the extension ZIP.

## Compatibility

| Blender | Package | Install method |
|---|---|---|
| 5.2 LTS | `Origo-2.0.0.zip` | Get Extensions ▸ Install from Disk |
| 5.2 LTS | `Origo-1.1.0.zip` (previous) | Get Extensions ▸ Install from Disk |
| 4.2 – 4.5 | `legacy/origin_studio.py` (v1.0) | Add-ons ▸ Install Legacy Add-on |
| < 4.2 | — | not supported |

## Changelog

### 2.0.0 — the icon release
- **All UI icons rebuilt**: a custom, color-coded 38-icon set now ships inside the package (`origo/icons/`) and is used on every button and panel header — the axis picker, the per-axis position buttons, the quick presets, the cursor tools, the drop options and the randomize controls.
- New **segmented option buttons** built on the new icons: `World / Local`, `Median / Bounds / Active`, `Surface / Ground` — the active option stays lit.
- New **Shuffle** button: one click = next seed + live re-randomize.
- **Full code review and rework** for Blender 5.2 (numpy-based world-space evaluation, cleaner geometry and BVH helpers).
- Verified by a 110-check automated test suite run inside real Blender 5.2.6 (`tests/test_origo.py`) — every operator, panel branch and icon was exercised.

### 1.1.0 — Origo
- Renamed **Origin Studio → Origo** (new sidebar tab, operator ids and settings paths).
- Per-axis buttons now **stay lit** after being pressed; the Quick presets update the lights as well.
- Removed the helper captions under the rows for a cleaner panel.
- **Drop to Surface** reworked: *More Options* now keeps only **Only on** and **Contact** (visible in Surface mode).
- **Randomize** rebuilt from scratch: a single live **Seed** + **Location / Rotation / Scale** checkboxes (only enabled ones are randomized) + **Reset**.

### 1.0.0 — Origin Studio
- Initial release: per-axis origin placement (World/Local, Top/Mid/Down), quick presets Ground/Center, big Edit-Mode "Cursor → Selection" button.

## Testing

`tests/test_origo.py` is a self-contained test suite that runs **inside Blender** and checks
all 8 operators (per-axis buttons, quick presets, cursor tools, origin-to-selection, drop,
shuffle, reset, option buttons), the panel `poll()` functions, a `draw()` smoke test of every
panel in every state branch, all 38 icon references, the **V** hotkey registration and the
register/unregister round-trip — 110 automated checks in total.

```bash
# headless
blender --background --factory-startup --python tests/test_origo.py
# with a window context (also covers the view3d snap operators)
xvfb-run -a blender --factory-startup --python tests/test_origo.py
```

The suite was executed against **Blender 5.2.6 LTS**: **110 passed, 0 failed**
(see [`tests/test_report.txt`](tests/test_report.txt)).

## How the origin move works (for the curious)
Origo computes the requested point on the object's **evaluated** geometry (modifiers included), temporarily moves the 3D cursor there and runs Blender's own `origin_set(type='ORIGIN_CURSOR')` — then restores the cursor and selection. Result: one undo step per click, nothing jumps, children stay put.

## Repository layout
- `origo/` — extension package (`blender_manifest.toml` + `__init__.py` + `icons/`), targets Blender 5.2.
- `legacy/origin_studio.py` — single-file legacy add-on for Blender 4.2 – 4.5.
- `tests/` — in-Blender test suite + latest report.
- `docs/` — artwork (poster, icon sheet).

## License
GPL-3.0-or-later — see [LICENSE](LICENSE).

---

## مستندات فارسی

**Origo** (نام قبلی: Origin Studio) یک افزونهٔ رایگان و متن‌باز برای تغییر سریع اورجین آبجکت‌ها در بلندر است. در ویوپورت کلید **N** را بزنید و تب **Origo** را باز کنید.

### نسخهٔ ۲.۰ — ایکن‌ها از نو ساخته شدند
در این نسخه **تمام ایکن‌های رابط کاربری از نو طراحی و بازسازی شده‌اند**: یک ست آیکون اختصاصی ۳۸ تایی (محدب، رنگ‌بندی‌شده) داخل خود پکیج قرار گرفته و روی همهٔ دکمه‌ها و سرتیتر پنل‌ها استفاده شده — انتخاب‌گر محورها، دکمه‌های موقعیت هر محور، پریست‌های Quick، ابزارهای کرسر، گزینه‌های Drop و کنترل‌های Randomize. ایکن‌های قدیمی بلندر (فلش و نقطه) کاملاً حذف شده‌اند و هر دکمه حالا از روی شکل **و** رنگش قابل تشخیص است.

کد هم **از اول بازبینی و بازنویسی شده** است: محاسبات فضای جهانی با numpy، دکمه‌های تنظیمات جدید (World/Local و…) با ایکن اختصاصی، دکمهٔ تازهٔ **Shuffle** و صفحهٔ About/Preferences بازطراحی‌شده.

### نصب (بلندر ۵.۲)
1. فایل `Origo-2.0.0.zip` را از [آخرین Release](https://github.com/WilmaStudio/Origo/releases/latest) دانلود کنید و بازش نکنید.
2. در بلندر: `Edit ▸ Preferences ▸ Get Extensions`.
3. از منوی فلشِ کنار جعبهٔ جستجو **Install from Disk** را بزنید و همان ZIP را انتخاب کنید — یا ZIP را مستقیم روی پنجرهٔ بلندر درگ‌اندروپ کنید.
4. کلید **N** را بزنید و تب **Origo** را باز کنید.

### امکانات در یک نگاه
- **Origin**: انتخاب World/Local و سه دکمه برای هر محور (X: Left/Center/Right — Y: Front/Center/Back — Z: Bottom/Middle/Top). دکمهٔ انتخاب‌شده **روشن می‌ماند** و پریست‌های Quick هم چراغ‌ها را به‌روز می‌کنند.
- **3D Cursor**: دکمهٔ بزرگ «Cursor to Selection» به‌همراه حالت‌های Median/Bounds/Active و «Origin to Selection» در Edit Mode.
- **Drop to Surface**: نشاندن آبجکت‌ها روی سطح زیرشان (کلید **V**) — در More Options فقط **Only on** و **Contact** مانده‌اند.
- **Randomize**: فقط یک **Seed** که با تغییرش چیدمان به‌صورت لایو عوض می‌شود، تیک‌های Location / Rotation / Scale (فقط فعال‌ها رندوم می‌شوند)، دکمهٔ **Shuffle** و دکمهٔ **Reset**.

### تست
مجموعهٔ تست خودکار `tests/test_origo.py` داخل خود بلندر اجرا می‌شود و **۱۱۰ بررسی** را روی همهٔ دکمه‌ها و پنل‌ها انجام می‌دهد. این مجموعه روی **بلندر 5.2.6** اجرا شده و نتیجه: **۱۱۰ موفق، ۰ خطا** (گزارش کامل در [`tests/test_report.txt`](tests/test_report.txt)).

### نصب Legacy برای بلندر ۴.۲ تا ۴.۵
فایل [`legacy/origin_studio.py`](legacy/origin_studio.py) را دانلود و از طریق `Add-ons ▸ Install Legacy Add-on` نصب کنید (در بلندر ۵ به بعد این روش حذف شده است).
