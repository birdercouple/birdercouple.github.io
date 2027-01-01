#!/usr/bin/env python3
"""
Local drag-and-drop editor for the photo order (never published, nothing changes online).

    python3 scripts/edit_site.py            # then use the browser tab it opens; Ctrl+C to stop

Serves the site at http://localhost:8800 with an edit bar on the pages. There you can:
  * bird-group pages / All Species: click "Home" on a photo to add it to the end of the home page;
    photos already on the home page show a green "✓ Home" (click it to take the photo off again).
    "Cover" makes a photo its bird group's cover on the Bird Groups page (gallery.html); the
    current cover shows a blue "✓ Cover".
  * bird-group pages / All Species: drag a photo onto another one of the same species to
    move it there; drop it onto the large photo, or click "make large" on a photo, to make it the
    species' large ("lead") photo. A chosen large photo stays large when photos are added or
    deleted; "automatic" on it hands the choice back to the layout.
  * bird-group pages / All Species: click the trash button on a photo to delete it. It is moved
    to the macOS Trash (recoverable), removed from photos.json and the home page, and the
    species' remaining photos are renumbered 1..n (links and thumbnails updated). Photos used
    by a hand-written part of a page (e.g. the index.html hero) can't be deleted here. "Undo delete" in the edit
    bar reverses the most recent delete (repeatable), including the renumbering.
  * home page: drag photos to reorder them; "✕ Remove" takes a photo off the home page (it stays
    on the bird-group and All Species pages).
Each change is saved to assets/data/photos.json, the site is rebuilt (scripts/build_site.py)
and the page reloads. Review and commit the changes as usual.
"""
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser

SITE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(SITE, "assets/data/photos.json")
BUILD = os.path.join(SITE, "scripts/build_site.py")
GALLERY = os.path.join(SITE, "assets/img/gallery")
THUMBS = os.path.join(SITE, "assets/img/thumbs/gallery")
TRASH = os.path.expanduser("~/.Trash")
UNDO = os.path.join(SITE, "scripts/.edit_undo.json")     # deletes that can be undone (local only, gitignored)
PORT = 8800
lock = threading.Lock()

EDITOR_CSS = """
#edit-bar { position: fixed; left: 0; right: 0; bottom: 0; z-index: 100000; background: #c8953c; color: #111;
  font: 600 13px/1.4 -apple-system, BlinkMacSystemFont, sans-serif; padding: 8px 16px; text-align: center;
  box-shadow: 0 -4px 16px rgba(0,0,0,.4); }
#edit-bar #edit-status { margin-left: 12px; font-weight: 700; }
.edit-draggable { cursor: grab; }
.edit-dragging { opacity: .35; }
.edit-over { outline: 3px dashed #c8953c; outline-offset: 2px; }
.edit-over-lead { outline: 4px solid #fff; outline-offset: 2px; }
.edit-del { position: absolute; top: 6px; right: 6px; z-index: 5; width: 30px; height: 30px; border-radius: 50%;
  border: 0; background: rgba(0,0,0,.65); color: #fff; font-size: 15px; line-height: 30px; padding: 0; cursor: pointer;
  opacity: 0; transition: opacity .15s, background .15s; }
.ph:hover .edit-del, .edit-del:focus { opacity: 1; }
.edit-del:hover { background: #b3261e; }
.edit-big { position: absolute; top: 6px; left: 6px; z-index: 5; height: 30px; border-radius: 15px; border: 0; padding: 0 10px;
  background: rgba(0,0,0,.65); color: #fff; font: 600 12px/30px -apple-system, BlinkMacSystemFont, sans-serif; cursor: pointer;
  opacity: 0; transition: opacity .15s, background .15s; }
.ph:hover .edit-big, .edit-big:focus { opacity: 1; }
.edit-big:hover { background: #c8953c; color: #111; }
#edit-undo { margin-right: 14px; border: 0; border-radius: 4px; padding: 4px 10px; background: #111; color: #fff;
  font: 600 12px/1.4 -apple-system, BlinkMacSystemFont, sans-serif; cursor: pointer; }
#edit-undo:hover { background: #333; }
.edit-home { position: absolute; top: 6px; right: 42px; z-index: 5; height: 30px; border-radius: 15px; border: 0; padding: 0 10px;
  background: rgba(0,0,0,.65); color: #fff; font: 600 12px/30px -apple-system, BlinkMacSystemFont, sans-serif; cursor: pointer;
  opacity: 0; transition: opacity .15s, background .15s; }
.ph:hover .edit-home, .edit-home:focus { opacity: 1; }
.edit-home:hover { background: #c8953c; color: #111; }
.edit-home.on { opacity: 1; background: #2e7d32; color: #fff; }
.edit-home.on:hover { background: #b3261e; }
.edit-home-off { position: absolute; top: 8px; right: 8px; z-index: 6; height: 30px; border-radius: 15px; border: 0; padding: 0 10px;
  background: rgba(0,0,0,.7); color: #fff; font: 600 12px/30px -apple-system, BlinkMacSystemFont, sans-serif; cursor: pointer;
  opacity: 0; transition: opacity .15s, background .15s; }
.gallery-item:hover .edit-home-off, .edit-home-off:focus { opacity: 1; }
.edit-home-off:hover { background: #b3261e; }
.edit-cover { position: absolute; bottom: 6px; left: 6px; z-index: 5; height: 30px; border-radius: 15px; border: 0; padding: 0 10px;
  background: rgba(0,0,0,.65); color: #fff; font: 600 12px/30px -apple-system, BlinkMacSystemFont, sans-serif; cursor: pointer;
  opacity: 0; transition: opacity .15s, background .15s; }
.ph:hover .edit-cover, .edit-cover:focus { opacity: 1; }
.edit-cover:hover { background: #c8953c; color: #111; }
.edit-cover.on { opacity: 1; background: #1565c0; color: #fff; cursor: default; }
"""

EDITOR_JS = r"""
(function () {
  var bar = document.createElement('div');
  bar.id = 'edit-bar';
  document.body.appendChild(bar);
  var status = function (t) { var s = document.getElementById('edit-status'); if (s) s.textContent = t; };

  var y = sessionStorage.getItem('edit-scroll');
  if (y !== null) { sessionStorage.removeItem('edit-scroll'); window.addEventListener('load', function () { window.scrollTo(0, +y); }); }

  function fileOf(el) {
    var a = el.matches('a.glightbox') ? el : el.querySelector('a.glightbox');
    var m = a && a.getAttribute('href').match(/assets\/img\/gallery\/(.+)$/);
    return m ? decodeURIComponent(m[1]) : null;
  }
  function save(payload) {
    status('Saving and rebuilding…');
    fetch('/__edit/save', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (!j.ok) { status('Not saved: ' + j.error); return; }
        sessionStorage.setItem('edit-scroll', window.scrollY);
        location.reload();
      })
      .catch(function (e) { status('Not saved: ' + e); });
  }
  // the large photo is the one whose lead class is active at the current screen width (CSS order -2)
  function isLead(el) { return getComputedStyle(el).order === '-2'; }

  // Make the items of each container draggable; onDrop(dragged, target) after a drop on another item.
  function sortable(container, itemSelector, onDrop) {
    var items = function () { return Array.prototype.slice.call(container.querySelectorAll(itemSelector)); };
    var dragged = null;
    items().forEach(function (it) {
      it.setAttribute('draggable', 'true');
      it.classList.add('edit-draggable');
      Array.prototype.forEach.call(it.querySelectorAll('a, img'), function (x) { x.setAttribute('draggable', 'false'); });
      it.addEventListener('dragstart', function (e) {
        dragged = it; it.classList.add('edit-dragging');
        e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', fileOf(it) || '');
      });
      it.addEventListener('dragend', function () {
        it.classList.remove('edit-dragging'); dragged = null;
        items().forEach(function (x) { x.classList.remove('edit-over', 'edit-over-lead'); });
      });
      it.addEventListener('dragover', function (e) {
        if (!dragged || dragged === it) return;
        e.preventDefault();
        it.classList.add(onDrop.leadAware && isLead(it) ? 'edit-over-lead' : 'edit-over');
      });
      it.addEventListener('dragleave', function () { it.classList.remove('edit-over', 'edit-over-lead'); });
      it.addEventListener('drop', function (e) {
        e.preventDefault();
        if (dragged && dragged !== it) onDrop(dragged, it, items());
      });
    });
  }
  // move dragged to target's position in the list (after it when moving forward, before it when moving back)
  function moved(list, dragged, target) {
    var files = list.map(fileOf), from = files.indexOf(fileOf(dragged)), to = files.indexOf(fileOf(target));
    files.splice(from, 1); files.splice(to, 0, fileOf(dragged));
    return files;
  }

  var button = function (cls, html, title, onClick) {
    var b = document.createElement('button');
    b.type = 'button'; b.className = cls; b.title = title; b.innerHTML = html;
    b.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); onClick(); });   // not the lightbox
    return b;
  };
  // the editor's state: deletes that can be undone, photos on the home page
  var state = fetch('/__edit/state').then(function (r) { return r.json(); });

  var cards = document.querySelectorAll('.species-cards .card');
  if (cards.length) {
    bar.innerHTML = 'EDIT MODE &mdash; click &#127968; Home on a photo to put it on (or take it off) the home page; ' +
                    '&#128444; Cover makes it its bird group\'s photo on the Bird Groups page; ' +
                    'drag a photo onto another of the same species to move it there; ' +
                    'drop it on the large photo (or click &#9733;) to make it the large one; &#128465; deletes a photo.' +
                    '<span id="edit-status"></span>';
    state.then(function (st) {
      var onHome = {};
      (st.home || []).forEach(function (f) { onHome[f] = true; });
      Array.prototype.forEach.call(document.querySelectorAll('.species-cards .ph'), function (ph) {
        var f = fileOf(ph);
        var b = onHome[f]
          ? button('edit-home on', '&#10003; Home', 'On the home page. Click to take it off (the photo stays here).',
                   function () { save({ type: 'home', file: f, on: false }); })
          : button('edit-home', '&#127968; Home', 'Add this photo to the end of the home page',
                   function () { save({ type: 'home', file: f, on: true }); });
        ph.appendChild(b);
        var g = (st.group_of || {})[f.split('/')[0]], title = (st.group_titles || {})[g] || g;
        if (g && (st.covers || {})[g] === f) {
          ph.appendChild(button('edit-cover on', '&#10003; Cover', 'The cover of ' + title + ' on the Bird Groups page. ' +
                                'To change it, click Cover on another photo of this group.',
                                function () { status('This is already the cover of ' + title); }));
        } else if (g) {
          ph.appendChild(button('edit-cover', '&#128444; Cover', 'Make this the cover of ' + title + ' on the Bird Groups page',
                                function () { save({ type: 'cover', group: g, file: f }); }));
        }
      });
      var n = (st.home || []).length;
      status(n + ' photo' + (n === 1 ? '' : 's') + ' on the home page');
    });
    Array.prototype.forEach.call(cards, function (card) {
      var photos = card.querySelectorAll('.ph');
      Array.prototype.forEach.call(photos, function (ph) {
        if (photos.length < 2) return;
        var f = fileOf(ph);
        if (card.getAttribute('data-lead') === f)
          ph.appendChild(button('edit-big', '&#8634; automatic', 'Stop keeping this photo large (layout chooses automatically)',
                                function () { save({ type: 'lead', species: card.id, file: null }); }));
        else
          ph.appendChild(button('edit-big', '&#9733; make large', 'Always show this photo large',
                                function () { save({ type: 'lead', species: card.id, file: f }); }));
      });
      Array.prototype.forEach.call(photos, function (ph) {
        var b = document.createElement('button');
        b.type = 'button'; b.className = 'edit-del'; b.title = 'Delete this photo'; b.innerHTML = '&#128465;';
        b.addEventListener('click', function (e) {
          e.preventDefault(); e.stopPropagation();          // don't open the lightbox
          var f = fileOf(ph);
          if (confirm('Delete ' + f + '?\n\nIt is removed from the site and moved to the Trash, and the other ' +
                      'photos of this species are renumbered.')) save({ type: 'delete', file: f });
        });
        ph.appendChild(b);
      });
      var handler = function (dragged, target, list) {
        if (isLead(target)) save({ type: 'lead', species: card.id, file: fileOf(dragged) });
        else save({ type: 'species-order', species: card.id, files: moved(list, dragged, target) });
      };
      handler.leadAware = true;
      sortable(card.querySelector('.photos'), '.ph', handler);
    });
  } else if (document.querySelector('#gallery.gallery--home')) {
    bar.innerHTML = 'EDIT MODE &mdash; drag photos to reorder the home page; &#10005; takes a photo off the home page ' +
                    '(it stays on the species pages). Add photos from All Species. ' +
                    '(Portraits shown uncropped stay in the block at the bottom.)<span id="edit-status"></span>';
    var grid = document.querySelector('#gallery.gallery--home .container-fluid > .row');
    Array.prototype.forEach.call(grid.querySelectorAll('.gallery-item'), function (item) {
      var f = fileOf(item);
      if (f) item.appendChild(button('edit-home-off', '&#10005; Remove', 'Take this photo off the home page (it stays on the species pages)',
                                     function () { save({ type: 'home', file: f, on: false }); }));
    });
    sortable(grid, '.col-xl-3', function (dragged, target, list) {
      save({ type: 'home-order', files: moved(list, dragged, target) });
    });
  } else {
    bar.innerHTML = 'EDIT MODE &mdash; nothing to arrange on this page. Open the home page, a bird group or All Species.' +
                    '<span id="edit-status"></span>';
  }

  // "Undo delete" button, while there are deletes to undo (most recent first)
  state.then(function (st) {
    if (!st.undo || !st.undo.length) return;
    var last = st.undo[st.undo.length - 1];
    var b = document.createElement('button');
    b.type = 'button'; b.id = 'edit-undo';
    b.innerHTML = '&#8630; Undo delete (' + last.file.split('/').pop() + ')';
    b.title = 'Deleted ' + last.when + (st.undo.length > 1 ? ' — ' + (st.undo.length - 1) + ' earlier delete(s) can be undone after this' : '');
    b.addEventListener('click', function () { save({ type: 'undo-delete' }); });
    bar.insertBefore(b, bar.firstChild);
  });
})();
"""


def load():
    return json.load(open(DATA, encoding="utf-8"))


def store(data):
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def apply(change):
    """Apply one change from the editor to photos.json. Returns an error message or None."""
    data = load()
    kind = change.get("type")
    if kind in ("lead", "species-order"):
        slug = change.get("species")
        if slug not in data["species"]:
            return f"unknown species {slug!r}"
        positions = [i for i, p in enumerate(data["photos"]) if p["file"].split("/")[0] == slug]
        current = [data["photos"][i]["file"] for i in positions]
        if kind == "lead":
            if change.get("file") is None:                     # back to automatic
                data["species"][slug].pop("lead", None)
            elif change["file"] not in current:
                return "that photo isn't one of this species' photos"
            else:
                data["species"][slug]["lead"] = change["file"]
        else:
            files = change.get("files") or []
            if sorted(files) != sorted(current):
                return "the page is out of date; reload it and try again"
            entries = {data["photos"][i]["file"]: data["photos"][i] for i in positions}
            for i, f in zip(positions, files):        # same slots in the list, new order
                data["photos"][i] = entries[f]
    elif kind == "delete":
        error = delete_photo(data, change.get("file"))
        if error:
            return error
    elif kind == "undo-delete":
        error = undo_delete(data)
        if error:
            return error
    elif kind == "home-order":
        files = change.get("files") or []
        entries = {(e if isinstance(e, str) else e["file"]): e for e in data["home"]}
        if sorted(files) != sorted(entries):
            return "the page is out of date; reload it and try again"
        data["home"] = [entries[f] for f in files]
    elif kind == "home":
        file = change.get("file")
        homes = [ref_of(e) for e in data["home"]]
        if change.get("on"):
            if file not in {p["file"] for p in data["photos"]}:
                return "that photo isn't on the site any more; reload the page"
            if file in homes:
                return "that photo is already on the home page"
            data["home"].append(file)          # end of the home page; drag it into place there
        else:
            if file not in homes:
                return "that photo isn't on the home page any more; reload the page"
            data["home"] = [e for e in data["home"] if ref_of(e) != file]
    elif kind == "cover":
        group = next((g for g in data["groups"] if g["slug"] == change.get("group")), None)
        file = change.get("file")
        if group is None:
            return f"unknown bird group {change.get('group')!r}"
        if file not in {p["file"] for p in data["photos"]}:
            return "that photo isn't on the site any more; reload the page"
        if data["species"].get(file.split("/")[0], {}).get("group") != group["slug"]:
            return f"that photo isn't in {group['title']}"
        group["cover"] = file
    else:
        return f"unknown change {kind!r}"
    store(data)
    return None


def generated_pages(data):
    return {f'{g["slug"]}.html' for g in data["groups"]} | {"species.html", "gallery.html", "README.html"}


def current_covers(data):
    """{group slug: cover photo} as shown on gallery.html: the pinned "cover", else what the build picked."""
    covers = {g["slug"]: g["cover"] for g in data["groups"] if g.get("cover")}
    path = os.path.join(SITE, "gallery.html")
    if os.path.exists(path):
        text = open(path, encoding="utf-8").read()
        stems = {os.path.splitext(p["file"])[0]: p["file"] for p in data["photos"]}
        for g, stem in re.findall(r'<a href="([a-z-]+)\.html" class="group-card">\s*<img src="assets/img/'
                                  r'(?:thumbs/)?gallery/([^"]+)\.\w+"', text):
            if g not in covers and stem in stems:
                covers[g] = stems[stem]
    return covers


def hand_written(data):
    """(page name, text) of the parts of pages not generated by build_site.py."""
    for fn in sorted(os.listdir(SITE)):
        if not fn.endswith(".html") or fn in generated_pages(data):
            continue
        text = open(os.path.join(SITE, fn), encoding="utf-8").read()
        if fn == "index.html" and '<section id="gallery"' in text:     # its photo grid is generated
            a = text.index('<section id="gallery"')
            b = text.index("</section><!-- End Gallery Section -->")
            text = text[:a] + text[b:]
        if fn == "catalog.html" and '<section id="services"' in text:    # its species tile grid is generated
            a = text.index('<section id="services"')
            b = text.index("</section><!-- End Services Section -->")
            text = text[:a] + text[b:]
        yield fn, text


def load_undo():
    try:
        return json.load(open(UNDO, encoding="utf-8"))
    except (OSError, ValueError):
        return []


def store_undo(stack):
    with open(UNDO, "w", encoding="utf-8") as f:
        json.dump(stack[-50:], f, indent=2, ensure_ascii=False)
        f.write("\n")


def ref_of(e):
    return e if isinstance(e, str) else e["file"]


def rename_photos(data, rename):
    """Rename photo files (old -> new, e.g. "slug/x3.jpg" -> "slug/x2.jpg") everywhere: on disk, their
    thumbnails, photos.json (photos, home, lead, catalog, cover) and links on hand-written pages."""
    if not rename:
        return
    for old in rename:                                   # two steps, so 3->2 and 2->1 can't collide
        os.rename(os.path.join(GALLERY, old), os.path.join(GALLERY, old + ".tmp"))
    for old, new in rename.items():
        os.rename(os.path.join(GALLERY, old + ".tmp"), os.path.join(GALLERY, new))
    # thumbnails are only refreshed when the photo is newer, so drop the ones of renamed files
    for f in {x for pair in rename.items() for x in pair}:
        t = os.path.join(THUMBS, os.path.splitext(f)[0] + ".jpg")
        if os.path.exists(t):
            os.remove(t)
    new_of = lambda f: rename.get(f, f)
    for p in data["photos"]:
        p["file"] = new_of(p["file"])
    data["home"] = [new_of(e) if isinstance(e, str) else {**e, "file": new_of(e["file"])} for e in data["home"]]
    for info in data["species"].values():
        for key in ("lead", "catalog"):
            if info.get(key):
                info[key] = new_of(info[key])
    for g in data["groups"]:
        if g.get("cover"):
            g["cover"] = new_of(g["cover"])
    stems = {os.path.splitext(o)[0]: os.path.splitext(n)[0] for o, n in rename.items()}
    pat = re.compile(r"gallery/(" + "|".join(re.escape(k) for k in stems) + r")\.jpe?g")
    for fn in os.listdir(SITE):
        if fn.endswith(".html") and fn not in generated_pages(data):
            full = os.path.join(SITE, fn)
            text = open(full, encoding="utf-8").read()
            new_text = pat.sub(lambda m: f"gallery/{stems[m.group(1)]}.jpg", text)   # one pass: no chaining
            if new_text != text:
                open(full, "w", encoding="utf-8").write(new_text)
    print("Renamed: " + ", ".join(f"{os.path.basename(o)} -> {os.path.basename(n)}" for o, n in rename.items()))


def delete_photo(data, file):
    """Remove a photo (to the Trash), then renumber the species' photos 1..n. Changes data in place
    and records how to undo it."""
    entry = next((p for p in data["photos"] if p["file"] == file), None)
    path = os.path.join(GALLERY, file or "")
    if entry is None or not os.path.isfile(path):
        return "that photo isn't on the site any more; reload the page"
    stem = os.path.splitext(file)[0]
    for fn, text in hand_written(data):
        if re.search(r"gallery/" + re.escape(stem) + r"\.(jpe?g|png)", text):
            return f"{file} is used on {fn}; remove it there first"
    slug = file.split("/")[0]
    homes = [ref_of(e) for e in data["home"]]
    undo = {
        "file": file, "entry": entry, "index": data["photos"].index(entry),
        "home": data["home"][homes.index(file)] if file in homes else None,
        "home_index": homes.index(file) if file in homes else None,
        "lead": data["species"].get(slug, {}).get("lead") == file,
        "catalog": data["species"].get(slug, {}).get("catalog") == file,
        "covers": [g["slug"] for g in data["groups"] if g.get("cover") == file],
        "when": time.strftime("%Y-%m-%d %H:%M:%S"),
    }

    # 1. move the file to the Trash (never overwrite something already there)
    name = os.path.basename(file)
    dest = os.path.join(TRASH, name)
    if os.path.exists(dest):
        base, ext = os.path.splitext(name)
        dest = os.path.join(TRASH, f"{base} {time.strftime('%Y-%m-%d %H.%M.%S')}{ext}")
    shutil.move(path, dest)
    undo["trashed"] = dest
    print(f"Moved {file} to the Trash ({dest}).")

    # 2. forget it in photos.json
    data["photos"].remove(entry)
    data["home"] = [e for e in data["home"] if ref_of(e) != file]
    if undo["lead"]:
        del data["species"][slug]["lead"]
    if undo["catalog"]:
        del data["species"][slug]["catalog"]
    for g in data["groups"]:
        if g.get("cover") == file:
            del g["cover"]
    t = os.path.join(THUMBS, stem + ".jpg")
    if os.path.exists(t):
        os.remove(t)

    # 3. renumber the species' remaining photos 1..n (keeping their numeric order)
    fb = slug.replace("-", "_")
    folder = os.path.join(GALLERY, slug)
    def num(fn):
        m = re.search(r"(\d+)\.jpe?g$", fn, re.I)
        return (0, int(m.group(1))) if m else (1, fn)
    files = sorted((f for f in os.listdir(folder) if f.lower().endswith((".jpg", ".jpeg"))), key=num)
    rename = {f"{slug}/{f}": f"{slug}/{fb}{i}.jpg" for i, f in enumerate(files, 1) if f != f"{fb}{i}.jpg"}
    rename_photos(data, rename)
    undo["renamed"] = rename
    if not files:
        os.rmdir(folder)
    store_undo(load_undo() + [undo])
    return None


def undo_delete(data):
    """Undo the most recent delete: reverse the renumbering, bring the photo back from the Trash and
    restore its caption, position, home-page spot and lead/cover settings. Changes data in place."""
    stack = load_undo()
    if not stack:
        return "there is no delete to undo"
    u = stack[-1]
    file, slug = u["file"], u["file"].split("/")[0]
    if not os.path.isfile(u["trashed"]):
        stack.pop(); store_undo(stack)
        return (f"{os.path.basename(u['file'])} is no longer in the Trash (put back or emptied?). "
                "If you put it back by hand, ask Claude to re-add it to photos.json")
    back = {new: old for old, new in u["renamed"].items()}
    known = {p["file"] for p in data["photos"]}
    still = f" It's still in the Trash ({os.path.basename(u['trashed'])}); ask Claude to add it back if you want it."
    if any(not os.path.isfile(os.path.join(GALLERY, n)) or n not in known for n in back):
        stack.pop(); store_undo(stack)
        return f"the {slug} photos have changed since that delete, so it can't be undone automatically." + still
    occupied = os.path.exists(os.path.join(GALLERY, file)) and file not in back
    if occupied or file in known - set(back):
        stack.pop(); store_undo(stack)
        return f"{file} exists again (put back by hand?), so undo would overwrite it." + still
    os.makedirs(os.path.join(GALLERY, slug), exist_ok=True)
    rename_photos(data, back)
    shutil.move(u["trashed"], os.path.join(GALLERY, file))
    data["photos"].insert(min(u["index"], len(data["photos"])), u["entry"])
    if u["home"] is not None:
        data["home"].insert(min(u["home_index"], len(data["home"])), u["home"])
    if u["lead"] and slug in data["species"]:
        data["species"][slug]["lead"] = file
    if u.get("catalog") and slug in data["species"]:
        data["species"][slug]["catalog"] = file
    for g in data["groups"]:
        if g["slug"] in u["covers"]:
            g["cover"] = file
    stack.pop()
    store_undo(stack)
    print(f"Restored {file} from the Trash.")
    return None


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=SITE, **kw)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        pass

    def send_text(self, body, ctype, code=200):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0].split("#")[0]
        if path == "/__edit/editor.js":
            return self.send_text(EDITOR_JS, "application/javascript; charset=utf-8")
        if path == "/__edit/state":
            undo = [{"file": u["file"], "when": u["when"]} for u in load_undo()]
            data = load()
            home = [ref_of(e) for e in data["home"]]
            return self.send_text(json.dumps({
                "undo": undo, "home": home, "covers": current_covers(data),
                "group_of": {slug: info["group"] for slug, info in data["species"].items()},
                "group_titles": {g["slug"]: g["title"] for g in data["groups"]},
            }), "application/json")
        if path == "/__edit/editor.css":
            return self.send_text(EDITOR_CSS, "text/css; charset=utf-8")
        if path == "/":
            path = "/index.html"
        if path.endswith(".html"):
            full = os.path.realpath(os.path.join(SITE, path.lstrip("/")))
            if full.startswith(SITE + os.sep) and os.path.isfile(full):
                page = open(full, encoding="utf-8").read()
                inject = ('<link href="/__edit/editor.css" rel="stylesheet">'
                          '<script src="/__edit/editor.js" defer></script>\n')
                page = page.replace("</body>", inject + "</body>", 1)
                return self.send_text(page, "text/html; charset=utf-8")
        return super().do_GET()

    def do_POST(self):
        if self.path != "/__edit/save":
            return self.send_text('{"ok": false, "error": "not found"}', "application/json", 404)
        try:
            change = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        except ValueError:
            return self.send_text('{"ok": false, "error": "bad request"}', "application/json", 400)
        with lock:
            error = apply(change)
            if not error:
                result = subprocess.run([sys.executable, BUILD], capture_output=True, text=True)
                if result.returncode:
                    error = "build failed: " + (result.stderr or result.stdout).strip()[-300:]
                else:
                    print(f"Saved {change['type']}" + (f" ({change['species']})" if change.get("species") else "")
                          + " and rebuilt the site.")
        self.send_text(json.dumps({"ok": not error, "error": error}), "application/json")


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://localhost:{PORT}/index.html"
    print(f"Editor running at {url}  (Ctrl+C to stop)")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
