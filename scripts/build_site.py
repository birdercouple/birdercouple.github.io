#!/usr/bin/env python3
"""
Builds the bird photo pages from one data file: assets/data/photos.json.

    python3 scripts/build_site.py

Generates (overwrites):
    gallery.html              overview of the bird groups (cover card per group)
    <group>.html              one page per bird group, photos grouped by species
    species.html              every species A-Z
    index.html                only the photo grid + nav; the rest of the page is hand-edited
    catalog.html              only the A-Z species tile grid; the rest of the page is hand-edited
and refreshes the top navigation menu on every other .html page.

Adding a photo:
    1. Put the image in assets/img/gallery/<species-slug>/ (new species: new folder, and add
       the slug to "species" in photos.json with its display name and group).
    2. Add an entry to "photos" in photos.json: {"file": "<species-slug>/<name>.jpg", "caption": "..."}
       Optional "crop": "12%" moves the crop of a portrait photo (in 4:3 tiles) toward the top.
    3. To feature it on the home page, add its file to the "home" list (order = display order).
    4. Run this script.
Photos of a species appear in the order they're listed in "photos". When a species card
shows one photo large, it is the species' optional "lead" (e.g. "lead": "american-robin/
american_robin4.jpg" in its "species" entry), else a home-page photo, else the first landscape.
catalog.html shows that same photo per species, unless the species has an optional "catalog"
entry naming a different one (e.g. "catalog": "zebra-dove/zebra_dove2.jpg").
To rearrange photos or pick the large one by drag and drop: python3 scripts/edit_site.py
Images found in the folders but missing from photos.json are still published (caption =
species name) and reported, so nothing silently disappears.
"""
import datetime
import html
import json
import os
import re
import struct
import subprocess
import sys

SITE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(SITE, "assets/data/photos.json")
TEMPLATE = os.path.join(SITE, "scripts/templates/page.html")
GALLERY = "assets/img/gallery"
IMAGE_EXTS = (".jpg", ".jpeg", ".png")

# Pages whose nav highlights a given top-level menu item.
NAV_ACTIVE = {"index.html": "home", "about.html": "about", "catalog.html": "catalog",
              "durgapuja2025.html": "misc", "kumortuli2026.html": "misc",
              "durgapuja2026.html": "misc"}


def natural_key(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    m = re.match(r"^(.*?)(\d+)$", stem)
    return (m.group(1), int(m.group(2))) if m else (stem, -1)


def image_size(path):
    """(width, height) of a JPEG or PNG without third-party libraries."""
    with open(path, "rb") as f:
        head = f.read(26)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", head[16:24])
        f.seek(2)
        while True:
            marker = f.read(2)
            if len(marker) < 2 or marker[0] != 0xFF:
                raise ValueError(f"not a JPEG: {path}")
            length = struct.unpack(">H", f.read(2))[0]
            if marker[1] in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">xHH", f.read(5))
                return w, h
            f.seek(length - 2, 1)


def esc(text):
    """Escape &, <, > and double quotes (apostrophes are fine inside "..." attributes)."""
    return html.escape(text, quote=False).replace('"', "&quot;")


# ---------------------------------------------------------------- data
def load():
    data = json.load(open(DATA, encoding="utf-8"))
    groups = data["groups"]
    group_by_slug = {g["slug"]: g for g in groups}
    species = data["species"]
    problems, notes = [], []

    for slug, info in species.items():
        if info.get("group") not in group_by_slug:
            problems.append(f'species "{slug}" has unknown group "{info.get("group")}"')

    photos, seen = [], set()
    for p in data["photos"]:
        f = p["file"]
        if f in seen:
            problems.append(f"photo listed twice: {f}")
            continue
        seen.add(f)
        if not os.path.exists(os.path.join(SITE, GALLERY, f)):
            problems.append(f"photo file not found: {GALLERY}/{f}")
            continue
        photos.append(dict(p))

    # images on disk that photos.json doesn't know about yet
    for folder in sorted(os.listdir(os.path.join(SITE, GALLERY))):
        full = os.path.join(SITE, GALLERY, folder)
        if not os.path.isdir(full):
            continue
        for fn in sorted(os.listdir(full), key=natural_key):
            if fn.startswith(".") or not fn.lower().endswith(IMAGE_EXTS):
                continue
            f = f"{folder}/{fn}"
            if f not in seen:
                name = species.get(folder, {}).get("name", folder.replace("-", " ").title())
                photos.append({"file": f, "caption": name})
                seen.add(f)
                notes.append(f"not in photos.json, published with caption '{name}': {f}")

    for p in photos:
        slug = p["file"].split("/")[0]
        if slug not in species:
            problems.append(f'species folder "{slug}" missing from "species" in photos.json')
            continue
        p["species"] = slug
        w, h = image_size(os.path.join(SITE, GALLERY, p["file"]))
        p["portrait"] = h > w

    by_file = {p["file"]: p for p in photos}
    home = []
    for entry in data.get("home", []):
        f = entry if isinstance(entry, str) else entry["file"]
        if f not in by_file:
            problems.append(f"home list photo not in photos: {f}")
            continue
        home.append((by_file[f], isinstance(entry, dict) and entry.get("fill", False)))

    if problems:
        sys.exit("photos.json problems:\n  " + "\n  ".join(problems))
    return groups, species, photos, home, notes


# ---------------------------------------------------------------- html pieces
def nav(active):
    def cls(key):
        return ' class="active"' if key == active else ""
    return f'''      <nav id="navbar" class="navbar">
        <ul>
          <li><a href="index.html"{cls("home")}>Home</a></li>
          <li><a href="about.html"{cls("about")}>About</a></li>
          <li class="dropdown"><a href="#"{cls("gallery")}><span>Gallery</span> <i class="bi bi-chevron-down dropdown-indicator"></i></a>
            <ul>
              <li><a href="gallery.html">Bird Groups</a></li>
              <li><a href="species.html">All Species</a></li>
            </ul>
          </li>
          <li><a href="catalog.html"{cls("catalog")}>Catalog</a></li>
          <li class="dropdown"><a href="#"{cls("misc")}><span>Misc</span> <i class="bi bi-chevron-down dropdown-indicator"></i></a>
            <ul>
              <li><a href="durgapuja2025.html">Durga Puja 2025</a></li>
              <li><a href="kumortuli2026.html">Kumortuli 2026</a></li>
              <li><a href="durgapuja2026.html">Durga Puja 2026</a></li>
            </ul>
          </li>
        </ul>
      </nav><!-- .navbar -->'''


def tile(p, fill=False, crop_portraits=False):
    """One gallery card. crop_portraits: page shows portraits as 4:3 crops (uniform grid)."""
    src = f"{GALLERY}/{p['file']}"
    cap = esc(p["caption"])
    classes = ["gallery-item"]
    if p["portrait"]:
        classes.append("gallery-item--portrait")
    if fill:
        classes.append("gallery-item--fill")
    classes.append("h-100")
    style = ""
    if p["portrait"] and (fill or crop_portraits) and p.get("crop"):
        style = f' style="object-position: center {p["crop"]};"'
    return f'''          <div class="col-xl-3 col-lg-4 col-md-6">
            <div class="{' '.join(classes)}">
              <img src="{src}" class="img-fluid" alt="{esc(p['caption'])}"{style}>
              <div class="gallery-links d-flex align-items-center justify-content-center">
                <a href="{src}" title="{cap}" class="glightbox preview-link">
                  <p align="center">{cap}<br><br>
                    <i class="bi bi-arrows-angle-expand" align="center"></i>
                  </p>
                </a>
              </div>
            </div>
          </div>
'''


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


# ---------------------------------------------------------------- species cards
# Group pages and species.html show one card per species on a column grid
# (styles in birds.css). Cards are packed densely, so a later small card fills a
# gap left at the end of a row. Each card is laid out so its rows come out full:
# a card width that divides the photo count, or else one photo shown large (2x2,
# the "lead") and/or 1-2 photos two rows tall (portraits first). Planned for each
# breakpoint, because the number of columns differs. A species with a "lead" set
# in photos.json always shows that photo large (when its photos can fill a card
# around it), so the choice survives adding or deleting photos.
CARD_BREAKPOINTS = [("xl", 4), ("lg", 3), ("sm", 2), ("xs", 2)]   # name, max columns inside a card
HOME_FILES = set()      # photos featured on the home page (preferred as the lead photo)


def card_plan(n, cols):
    """(card width, uses a 2x2 lead photo, number of two-row-tall photos) that fill whole rows."""
    if n <= cols:
        return n, False, 0
    if n % cols == 0:
        return cols, False, 0
    if cols - 1 >= 2 and n % (cols - 1) == 0 and n < 2 * cols:   # narrower card only for small species
        return cols - 1, False, 0
    missing = (-n) % cols                 # empty cells in the last row; a lead adds 3 cells, a tall photo 1
    for talls in range(n):
        for lead in (0, 1):
            if (3 * lead + talls) % cols == missing and lead + talls <= n:
                return cols, bool(lead), talls


def card_fills(w, n, lead, talls, portrait_lead=False):
    """True if a w-wide card with these tiles has no holes (simulates CSS dense auto-placement:
    lead first, then tall photos, then the rest, each in the first free spot). A portrait lead
    photo is 2 columns x 3 rows, a landscape one 2 x 2."""
    taken = set()
    lead_tile = (2, 3) if portrait_lead else (2, 2)
    tiles = [lead_tile] * lead + [(1, 2)] * talls + [(1, 1)] * (n - lead - talls)   # (columns, rows)
    for cs, rs in tiles:
        if cs > w:
            return False
        r = 0
        while True:
            spot = next((c for c in range(w - cs + 1)
                         if all((r + dr, c + dc) not in taken for dr in range(rs) for dc in range(cs))), None)
            if spot is not None:
                taken.update((r + dr, spot + dc) for dr in range(rs) for dc in range(cs))
                break
            r += 1
    rows = max(r for r, _ in taken) + 1
    return len(taken) == rows * w


def card_plan_with_lead(n, cols, portrait_lead=False):
    """Like card_plan, but always with a lead photo: the widest card that fills with a few tall photos
    (at most 2, or 1 per 4 photos for big species; fewest first), else any filling layout. None if impossible."""
    for max_talls in (max(2, n // 4), n - 1):
        for w in range(cols, 1, -1):
            for talls in range(min(max_talls, n - 1) + 1):
                if card_fills(w, n, 1, talls, portrait_lead):
                    return w, True, talls
    return None


def lead_photo(ps, info):
    """Index of the lead photo: the species' "lead" in photos.json, else a home-page pick, else the first landscape."""
    files = [p["file"] for p in ps]
    if info.get("lead") in files:
        return files.index(info["lead"])
    land = [i for i, p in enumerate(ps) if not p["portrait"]]
    fav = [i for i in land if ps[i]["file"] in HOME_FILES]
    return (fav or land or [0])[0]


def species_card(s, info, ps, group=None):
    pinned = len(ps) > 1 and info.get("lead") in {p["file"] for p in ps}
    li = lead_photo(ps, info)
    portrait_lead = ps[li]["portrait"]
    plans = {}
    for bp, cols in CARD_BREAKPOINTS:
        plan = card_plan(len(ps), cols)
        if pinned or (plan[1] and portrait_lead):      # chosen lead, or a portrait lead that needs its taller slot
            plan = card_plan_with_lead(len(ps), cols, portrait_lead) or plan
        plans[bp] = plan
    if not any(lead for _, lead, _ in plans.values()):
        li = None
    extra = [[] for _ in ps]
    if li is not None and portrait_lead:
        extra[li].append("lead-portrait")
    for bp, (w, lead, talls) in plans.items():
        if lead:
            extra[li].append(f"{bp}-lead")
        rest = sorted((i for i in range(len(ps)) if i != li), key=lambda i: (not ps[i]["portrait"], i))
        for i in rest[:talls]:
            extra[i].append(f"{bp}-tall")
    tiles = []
    for i, p in enumerate(ps):
        src, cap = f"{GALLERY}/{p['file']}", esc(p["caption"])
        w, h = size_of(src)
        style = f' style="object-position: center {p["crop"]};"' if p["portrait"] and p.get("crop") else ""
        cls = " ".join(["glightbox", "ph"] + extra[i])
        tiles.append(f'            <a href="{src}" class="{cls}" data-gallery="{s}" title="{cap}">'
                     f'<img src="{src}" alt="{cap}" width="{w}" height="{h}"{style}><span class="cap">{cap}</span></a>')
    group_link = ""
    if group:
        group_link = f' <span class="species-group"><a href="{group["slug"]}.html">{esc(group["title"])}</a></span>'
    widths = " ".join(f"{bp}-w{w}" for bp, (w, _, _) in plans.items())
    pin = f' data-lead="{info["lead"]}"' if pinned else ""     # used by the local editor (scripts/edit_site.py)
    return (f'        <div class="card {widths}" id="{s}"{pin}>\n'
            f'          <h3>{esc(info["name"])} <span class="species-count">{plural(len(ps), "photo")}</span>{group_link}</h3>\n'
            f'          <div class="photos">\n' + "\n".join(tiles) + "\n          </div>\n        </div>")


def species_sections(slugs, species, photos_by_species, groups_by_slug=None):
    """Jump list + one card per species."""
    jump = ['    <!-- ======= Species Jump List ======= -->', '    <section class="species-jumplist">']
    for s in slugs:
        jump.append(f'          <a href="#{s}">{esc(species[s]["name"])} <span class="count">({len(photos_by_species[s])})</span></a>')
    jump.append("    </section>\n")
    out = ['    <!-- ======= Gallery Section ======= -->',
           '    <section id="gallery" class="species-cards">',
           '      <div class="cards-wrap">',
           '      <div class="cards">']
    for s in slugs:
        group = groups_by_slug[species[s]["group"]] if groups_by_slug else None
        out.append(species_card(s, species[s], photos_by_species[s], group))
    out.append("      </div>")
    return "\n".join(jump), out


def page(title, hero_title, hero_text, content, active="gallery"):
    t = open(TEMPLATE, encoding="utf-8").read()
    hero = f"            <h2>{esc(hero_title)}</h2>\n            <p>{hero_text}</p>\n"
    return (t.replace("{{TITLE}}", esc(title)).replace("{{NAV}}", nav(active))
             .replace("{{HERO}}", hero).replace("{{CONTENT}}", content))


def write(name, text):
    path = os.path.join(SITE, name)
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
    if old != text:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    return old != text


# ---------------------------------------------------------------- pages
def build_group_pages(groups, species, photos_by_species):
    built = []
    for i, g in enumerate(groups):
        slugs = sorted((s for s in species if species[s]["group"] == g["slug"] and photos_by_species.get(s)),
                       key=lambda s: species[s]["name"].lower())
        n = sum(len(photos_by_species[s]) for s in slugs)
        jump, out = species_sections(slugs, species, photos_by_species)
        prev_g, next_g = groups[i - 1], groups[(i + 1) % len(groups)]
        out.append(f'''        <div class="text-center pb-4" style="font-size: 14px;">
          <a href="{prev_g["slug"]}.html">&larr; {esc(prev_g["title"])}</a>
          &nbsp;&nbsp;|&nbsp;&nbsp;<a href="gallery.html">All bird groups</a>&nbsp;&nbsp;|&nbsp;&nbsp;
          <a href="{next_g["slug"]}.html">{esc(next_g["title"])} &rarr;</a>
        </div>
''')
        out.append("      </div>\n    </section><!-- End Gallery Section -->")
        text = f'{esc(g["blurb"])} {plural(len(slugs), "species").replace("speciess", "species")}, {plural(n, "photo")}.'
        write(f'{g["slug"]}.html', page(g["title"], g["title"], text, jump + "\n" + "\n".join(out)))
        built.append((g, slugs, n))
    return built


def build_overview(built, home_files):
    cards = []
    for g, slugs, n in built:
        cover = g.get("cover")
        if not cover:
            group_photos = [p for s in slugs for p in photos_by_species_global[s]]
            landscapes = [p for p in group_photos if not p["portrait"]]
            featured = [p for p in landscapes if p["file"] in home_files]
            cover = (featured or landscapes or group_photos)[0]["file"]
        cards.append(f'''          <div class="col-xl-4 col-md-6">
            <a href="{g["slug"]}.html" class="group-card">
              <img src="{GALLERY}/{cover}" alt="{esc(g["title"])}" loading="lazy">
              <div class="group-card-text">
                <h3>{esc(g["title"])}</h3>
                <p>{esc(g["blurb"])}</p>
                <span class="group-card-count">{plural(len(slugs), "species").replace("speciess", "species")} &middot; {plural(n, "photo")}</span>
              </div>
            </a>
          </div>
''')
    content = ('    <!-- ======= Gallery Section ======= -->\n'
               '    <section id="gallery" class="gallery">\n'
               '      <div class="container-fluid">\n\n'
               '        <div class="row gy-4 justify-content-center">\n\n'
               + "".join(cards) +
               '\n        </div>\n\n'
               '        <p class="text-center pt-4" style="font-size: 14px;">Looking for a particular bird? '
               'See <a href="species.html">all species A&ndash;Z</a>.</p>\n\n'
               '      </div>\n    </section><!-- End Gallery Section -->')
    total = sum(n for _, _, n in built)
    write("gallery.html", page("Gallery", "Gallery",
                               f"Our bird photos, grouped by kind of bird. {total} photos in {len(built)} groups.", content))


def build_species_page(groups, species, photos_by_species):
    slugs = sorted((s for s in species if photos_by_species.get(s)), key=lambda s: species[s]["name"].lower())
    n = sum(len(photos_by_species[s]) for s in slugs)
    jump, out = species_sections(slugs, species, photos_by_species, {g["slug"]: g for g in groups})
    out.append("      </div>\n    </section><!-- End Gallery Section -->")
    write("species.html", page("All Species", "All Species",
                               f'Every bird on the site, A&ndash;Z. {len(slugs)} species, {n} photos. '
                               f'Prefer browsing by kind of bird? See the <a href="gallery.html">bird groups</a>.',
                               jump + "\n" + "\n".join(out)))


def catalog_photo(info, ps):
    """The photo shown for a species on catalog.html: its optional "catalog" pick, else its lead photo."""
    for p in ps:
        if p["file"] == info.get("catalog"):
            return p
    return ps[lead_photo(ps, info)]


def build_catalog(species, photos_by_species):
    """Regenerate the A-Z tile grid of catalog.html; the rest of the page is hand-edited."""
    path = os.path.join(SITE, "catalog.html")
    s = open(path, encoding="utf-8").read()
    slugs = sorted((x for x in species if photos_by_species.get(x)), key=lambda x: species[x]["name"].lower())
    tiles = []
    for slug in slugs:
        p = catalog_photo(species[slug], photos_by_species[slug])
        name = esc(species[slug]["name"])
        tiles.append(f'''          <div class="col-xl-2 col-md-6 d-flex">
            <div class="service-item position-relative">
              <img src="{thumb_for(f"{GALLERY}/{p['file']}")}" class="img-fluid" alt="{name}" width="200" loading="lazy" decoding="async">
              <p>{name}</p>
            </div>
          </div>
''')
    a = s.index('<div class="row gy-4">', s.index('<section id="services"'))
    b = s.index("</section><!-- End Services Section -->", a)
    s = s[:a] + '<div class="row gy-4">\n' + "".join(tiles) + "        </div>\n\n      </div>\n    " + s[b:]
    write("catalog.html", s)
    return len(slugs)


def build_index(home):
    path = os.path.join(SITE, "index.html")
    s = open(path, encoding="utf-8").read()
    top = [tile(p, fill=fill) for p, fill in home if fill or not p["portrait"]]
    bottom = [tile(p) for p, fill in home if p["portrait"] and not fill]
    grid = ('        <div class="row gy-4 justify-content-center">\n\n' + "".join(top))
    if bottom:
        # an empty full-width .row inside the flex row forces the portraits onto a new line
        grid += '\n          <div class="row gy-4 justify-content-center"></div>\n' + "".join(bottom)
    grid += "\n        </div>\n"
    a = s.index('<section id="gallery"')
    b = s.index("</section><!-- End Gallery Section -->")
    section = s[a:b]
    keep = section[:section.index('<div class="container-fluid">') + len('<div class="container-fluid">')]
    keep = keep.replace('<section id="gallery" class="gallery">', '<section id="gallery" class="gallery gallery--home">')
    s = s[:a] + keep + "\n\n" + grid + "\n      </div>\n    " + s[b:]
    # styles now come from birds.css
    if "assets/css/birds.css" not in s:
        link = '<link href="assets/css/main.css?v=3" rel="stylesheet">\n'
        s = s.replace(link, link + '  <link href="assets/css/birds.css?v=3" rel="stylesheet">\n', 1)
    write("index.html", s)


# ---------------------------------------------------------------- page speed
# Grid tiles show a small thumbnail; the full photo only loads when it's opened
# in the lightbox (the <a href> keeps pointing at the original).
THUMB_DIR = "assets/img/thumbs"      # mirrors assets/img/: thumbs/gallery/..., thumbs/misc/...
THUMB_WIDTH = 720                    # ~2x a grid tile's on-screen width
THUMB_QUALITY = 62
MAIN_JS_VERSION = 3                  # bump when assets/js/main.js changes (cache-busting)
FADE_DELAY_MS = 700                  # page fade-in delay (data-aos-delay on <main>)
_size_cache = {}
thumb_stats = {"made": 0}


def size_of(rel):
    if rel not in _size_cache:
        _size_cache[rel] = image_size(os.path.join(SITE, rel))
    return _size_cache[rel]


def thumb_for(original):
    """Path of the thumbnail for assets/img/<x>, creating/refreshing it if needed."""
    rel = original[len("assets/img/"):]
    thumb = f"{THUMB_DIR}/{os.path.splitext(rel)[0]}.jpg"
    src_path, dst_path = os.path.join(SITE, original), os.path.join(SITE, thumb)
    if not os.path.exists(dst_path) or os.path.getmtime(dst_path) < os.path.getmtime(src_path):
        os.makedirs(os.path.dirname(dst_path), exist_ok=True)
        w, _ = size_of(original)
        cmd = ["sips", "-s", "format", "jpeg", "-s", "formatOptions", str(THUMB_QUALITY)]
        if w > THUMB_WIDTH:
            cmd += ["--resampleWidth", str(THUMB_WIDTH)]
        subprocess.run(cmd + [src_path, "--out", dst_path], capture_output=True, check=True)
        thumb_stats["made"] += 1
    return thumb


IMG_TAG = re.compile(r'<img src="(assets/img/(?:thumbs/)?(?:gallery|misc)/[^"]+)"([^>]*)>')
TILE = re.compile(r'(<div class=")(gallery-item(?: [^"]*)?)(">\s*<img src="assets/img/(?:thumbs/)?((?:gallery|misc)/[^"]+)")')


def speed_up(s):
    """Thumbnails + lazy loading for photo <img>s, portrait tiles marked up front."""
    def original_of(src):
        if not src.startswith(THUMB_DIR + "/"):
            return src
        # thumbs are always .jpg; find the original whatever its extension
        base = "assets/img/" + os.path.splitext(src[len(THUMB_DIR) + 1:])[0]
        for ext in (".jpg", ".jpeg", ".png", ".JPG", ".JPEG", ".PNG"):
            if os.path.exists(os.path.join(SITE, base + ext)):
                return base + ext
        return None

    def img(m):
        src, attrs = m.group(1), m.group(2)
        orig = original_of(src)
        if not orig or not os.path.exists(os.path.join(SITE, orig)):
            return m.group(0)                       # leave unknown/missing images alone
        if 'loading="' not in attrs:
            attrs += ' loading="lazy"'
        if 'decoding="' not in attrs:
            attrs += ' decoding="async"'
        return f'<img src="{thumb_for(orig)}"{attrs}>'

    def tile(m):
        classes, rel = m.group(2).split(), m.group(4)
        path = f"assets/img/{rel}"
        if not os.path.exists(os.path.join(SITE, path)):      # tile already points at a thumb
            path = original_of(f"{THUMB_DIR}/{rel}")
        if path and "gallery-item--portrait" not in classes:
            w, h = size_of(path)
            if h > w:
                classes.insert(1, "gallery-item--portrait")
        return m.group(1) + " ".join(classes) + m.group(3)

    s = TILE.sub(tile, s)
    s = IMG_TAG.sub(img, s)
    s = re.sub(r'src="assets/js/main\.js(?:\?v=\d+)?"', f'src="assets/js/main.js?v={MAIN_JS_VERSION}"', s)
    s = re.sub(r'(<main id="main" data-aos="fade" data-aos-delay=")\d+(")', rf"\g<1>{FADE_DELAY_MS}\2", s)
    s = re.sub(r'(<section id="hero"[^>]*data-aos-delay=")\d+(")', rf"\g<1>{FADE_DELAY_MS}\2", s)
    return s


def prune_thumbs():
    """Delete thumbnails whose original photo no longer exists."""
    removed = 0
    root = os.path.join(SITE, THUMB_DIR)
    for dirpath, _, files in os.walk(root):
        for fn in files:
            if fn.startswith("."):
                continue
            rel = os.path.relpath(os.path.join(dirpath, fn), root)
            base = os.path.join(SITE, "assets/img", os.path.splitext(rel)[0])
            if not any(os.path.exists(base + e) for e in (".jpg", ".jpeg", ".png", ".JPG", ".JPEG", ".PNG")):
                os.remove(os.path.join(dirpath, fn))
                removed += 1
    return removed


def refresh_nav():
    """Update the menu, footer year and image loading (thumbnails/lazy) on every page."""
    for fn in sorted(os.listdir(SITE)):
        if not fn.endswith(".html"):
            continue
        path = os.path.join(SITE, fn)
        s = open(path, encoding="utf-8").read()
        if '<nav id="navbar"' not in s:
            continue
        a = s.index('      <nav id="navbar"') if '      <nav id="navbar"' in s else s.index('<nav id="navbar"')
        b = s.index("</nav><!-- .navbar -->") + len("</nav><!-- .navbar -->")
        s = s[:a] + nav(NAV_ACTIVE.get(fn, "gallery")) + s[b:]
        s = re.sub(r"Copyright 2020-\d{4} (<strong><span>Birder Couple</span></strong>\. All Rights Reserved)\.?",
                   rf"Copyright 2020-{datetime.date.today().year} \1.", s)
        write(fn, speed_up(s))


photos_by_species_global = {}


def main():
    groups, species, photos, home, notes = load()
    photos_by_species = {}
    for p in photos:
        photos_by_species.setdefault(p["species"], []).append(p)
    photos_by_species_global.update(photos_by_species)
    HOME_FILES.update(p["file"] for p, _ in home)
    for slug, info in species.items():
        if info.get("lead") and info["lead"] not in {p["file"] for p in photos_by_species.get(slug, [])}:
            notes.append(f'"lead" of species "{slug}" is not one of its photos: {info["lead"]}')

    built = build_group_pages(groups, species, photos_by_species)
    build_overview(built, {p["file"] for p, _ in home})
    build_species_page(groups, species, photos_by_species)
    build_index(home)
    n_catalog = build_catalog(species, photos_by_species)
    refresh_nav()

    print(f"Built gallery.html, species.html, index.html, catalog.html ({n_catalog} species) and {len(built)} group pages "
          f"({len(photos)} photos, {len(photos_by_species)} species, {len(home)} on the home page).")
    for g, slugs, n in built:
        print(f"  {g['slug']}.html: {len(slugs)} species, {n} photos")
    removed = prune_thumbs()
    print(f"Thumbnails: {thumb_stats['made']} created/updated" + (f", {removed} stale removed" if removed else ""))
    for n in notes:
        print("Note:", n)


if __name__ == "__main__":
    main()
