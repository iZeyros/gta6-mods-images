#!/usr/bin/env python3
"""Reprend le catalogue « Awesome GTA VI Mods » et y ajoute les images des mods.

Les images viennent du README de chaque mod sur GitHub. Rien n'est recopié : le
catalogue ne contient que leurs adresses. Sans image utilisable, la carte que
GitHub fabrique pour le dépôt sert de vignette.

    python ajouter_images.py            met à jour catalog.json et images.json
"""
import concurrent.futures as cf
import html
import json
import re
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SOURCE = "https://raw.githubusercontent.com/Zcc09/awesome-gta6-mods/main/catalog.json"
ICI = Path(__file__).resolve().parent
NOMS = ("README.md", "readme.md", "Readme.md", "README.MD", ".github/README.md", "docs/README.md", "README.en.md", "README_EN.md")
MAX_OCTETS = 8 * 1024 * 1024      # limite de Tequila
MAX_GIF = 3 * 1024 * 1024         # un GIF plus lourd ralentit la page
MAX_IMAGES = 6
AGE_MAX = 7 * 86400               # un mod inchangé est relu au bout d'une semaine
VERSION = 1                       # à augmenter pour tout relire

# Badges, compteurs, boutons de dons : pas des images du mod.
INUTILE = re.compile(
    r"shields\.io|badge|/workflows/|/actions/|star-history|buymeacoffee|ko-?fi|paypal|patreon|discord(app)?\.com/api|"
    r"visitor|hits\.|contrib\.rocks|trendshift|komarev|readme-stats|skillicons|capsule-render|typing-svg|"
    r"api\.|\.svg(\?|$)|flagcdn|/flags?/|emoji|youtube\.com|"
    r"qr-?_?code|[/_-]qr[._-]|wechat|weixin|alipay|qq-?group|donat|sponsor", re.I)
ADULTE = re.compile(r"\b(nude|nudity|naked|nsfw|ostim\w*|sex\w*|porn\w*|topless|18\+|erotic)\b", re.I)


def lire(url, limite=None, essais=3):
    """Les octets d'une adresse, ou None."""
    demande = urllib.request.Request(url, headers={"User-Agent": "catalogue-images-gta6"})
    for essai in range(essais):
        try:
            with urllib.request.urlopen(demande, timeout=25) as rep:
                taille = int(rep.headers.get("Content-Length") or 0)
                return rep.read(limite) if limite else rep.read(), taille
        except urllib.error.HTTPError as err:
            if err.code == 429 or err.code >= 500:
                time.sleep(3 * (essai + 1))
                continue
            return b"", 0         # la page dit non : inutile d'insister
        except (OSError, ValueError):
            time.sleep(1 + essai)
    return None, 0


def dimensions(debut):
    """(type, largeur, hauteur) d'après les premiers octets ; None si ce n'est pas une image lue par Tequila."""
    if debut[:4] == b"\x89PNG" and len(debut) >= 24:
        return ("png", *struct.unpack(">II", debut[16:24]))
    if debut[:4] == b"GIF8" and len(debut) >= 10:
        return ("gif", *struct.unpack("<HH", debut[6:10]))
    if debut[:4] == b"RIFF" and debut[8:12] == b"WEBP" and len(debut) >= 30:
        genre = debut[12:16]
        if genre == b"VP8X":
            return ("webp", 1 + int.from_bytes(debut[24:27], "little"), 1 + int.from_bytes(debut[27:30], "little"))
        if genre == b"VP8 ":
            l, h = struct.unpack("<HH", debut[26:30])
            return ("webp", l & 0x3FFF, h & 0x3FFF)
        bits = int.from_bytes(debut[21:25], "little")
        return ("webp", 1 + (bits & 0x3FFF), 1 + ((bits >> 14) & 0x3FFF))
    if debut[4:12] in (b"ftypavif", b"ftypavis"):
        return ("avif", 1280, 720)
    if debut[:3] == b"\xff\xd8\xff":
        i = 2
        while i + 9 < len(debut):
            if debut[i] != 0xFF:
                i += 1
                continue
            marque = debut[i + 1]
            if 0xC0 <= marque <= 0xCF and marque not in (0xC4, 0xC8, 0xCC):
                h, l = struct.unpack(">HH", debut[i + 5:i + 9])
                return ("jpeg", l, h)
            if marque in (0xFF, 0x01) or 0xD0 <= marque <= 0xD9:
                i += 1 if marque == 0xFF else 2
                continue
            i += 2 + struct.unpack(">H", debut[i + 2:i + 4])[0]
        return ("jpeg", 0, 0)
    return None


def adresses(texte, base, depot):
    """Les images du README, dans l'ordre, en adresses complètes."""
    texte = re.sub(r"```.*?```|<!--.*?-->", "", texte, flags=re.S)
    trouvees = []
    refs = {n.lower(): u for n, u in re.findall(r"^\s*\[([^\]]+)\]:\s*<?(\S+?)>?(?:\s|$)", texte, re.M)}
    motif = (r"!\[[^\]]*\]\(\s*<?([^)\s>]+)>?[^)]*\)|<img\b[^>]*?\bsrc\s*=\s*[\"']([^\"']+)[\"']|"
             r"!\[[^\]]*\]\[([^\]]+)\]|^\s*(https://github\.com/user-attachments/assets/[\w-]+)\s*$")
    for m in re.finditer(motif, texte, re.I | re.M):
        url = m[1] or m[2] or m[4] or refs.get((m[3] or "").lower())
        if not url:
            continue
        url = html.unescape(url).strip()
        if url.startswith("data:"):
            continue
        if url.startswith("/") and not url.startswith("//"):
            url = f"https://raw.githubusercontent.com/{depot}/HEAD{url}"
        url = urllib.parse.urljoin(base, url)
        # Une page « blob » ou « raw » de GitHub : le fichier lui-même.
        url = re.sub(r"^https?://github\.com/([^/]+/[^/]+)/(?:blob|raw)/([^?]+).*$", r"https://raw.githubusercontent.com/\1/\2", url)
        url = url.replace("http://", "https://", 1)
        url = urllib.parse.quote(url, safe=":/?&=#%+@,;~!$'()*[]")
        if url.startswith("https://") and not INUTILE.search(url) and url not in trouvees:
            trouvees.append(url)
    return trouvees


def images_de(depot):
    """Les images utilisables d'un dépôt, la meilleure vignette d'abord, et si toutes ont pu être vérifiées."""
    for nom in NOMS:
        base = f"https://raw.githubusercontent.com/{depot}/HEAD/{nom}"
        octets, _ = lire(base)
        if octets:
            break
    else:
        return [], True
    bonnes, sur = [], True
    for url in adresses(octets.decode("utf-8", "replace"), base, depot)[:14]:
        debut, taille = lire(url, 256 * 1024, essais=2)
        vue = dimensions(debut) if debut else None
        if debut is None:             # le site n'a pas répondu : à relire la prochaine fois
            sur = False
        if not vue or taille > (MAX_GIF if vue[0] == "gif" else MAX_OCTETS):
            continue
        genre, l, h = vue
        if l and (l < 300 or h < 120 or l / h > 6 or h / l > 2.6):   # icônes, bandeaux trop fins
            continue
        # Pour la vignette : large plutôt que haute, fixe plutôt qu'animée.
        note = (genre == "gif", bool(l) and not 1.2 <= l / h <= 3.2)
        bonnes.append((note, len(bonnes), url))
        if len(bonnes) == MAX_IMAGES:
            break
    if not bonnes:
        return [], sur
    premiere = min(bonnes)
    return [premiere[2]] + [b[2] for b in bonnes if b is not premiere], sur


def main():
    octets, _ = lire(SOURCE)
    if not octets:
        sys.exit("Le catalogue d'origine ne répond pas : rien n'est changé.")
    catalogue = json.loads(octets)
    mods = catalogue["mods"]
    if len(mods) < 50:
        sys.exit("Le catalogue d'origine semble vide : rien n'est changé.")
    memoire = ICI / "images.json"
    connu = json.loads(memoire.read_text("utf-8")) if memoire.exists() else {}
    maintenant = int(time.time())

    def depot_de(mod):
        m = re.match(r"https://github\.com/([^/]+/[^/#?]+)", mod.get("homepage") or mod.get("download_url", ""))
        return m[1] if m else None

    def frais(mod):
        c = connu.get(mod["id"])
        return c and c.get("v") == VERSION and c["date"] == mod.get("updated_at") and maintenant - c["lu"] < AGE_MAX

    a_lire = [m for m in mods if depot_de(m) and not frais(m)]
    print(f"{len(mods)} mods, {len(a_lire)} à lire")
    with cf.ThreadPoolExecutor(8) as equipe:
        for mod, (images, sur) in zip(a_lire, equipe.map(lambda m: images_de(depot_de(m)), a_lire)):
            connu[mod["id"]] = {"v": VERSION if sur else 0, "date": mod.get("updated_at"), "lu": maintenant, "images": images}

    vraies = cartes = 0
    for mod in mods:
        images = connu.get(mod["id"], {}).get("images") or []
        if ADULTE.search(" ".join([mod["title"], mod.get("summary", ""), mod.get("description", ""), *mod.get("tags", [])])):
            mod["adult"] = True       # Tequila n'affiche pas ses images
        if images:
            vraies += 1
        elif depot_de(mod):
            images = [f"https://opengraph.githubassets.com/1/{depot_de(mod)}"]
            cartes += 1
        if images:
            mod["thumbnails"] = images[:1]
            mod["screenshots"] = images
    catalogue["name"] = "Awesome GTA VI Mods (images)"
    presents = {m["id"] for m in mods}
    connu = {k: v for k, v in sorted(connu.items()) if k in presents}
    (ICI / "catalog.json").write_text(json.dumps(catalogue, ensure_ascii=False, indent=1) + "\n", "utf-8")
    memoire.write_text(json.dumps(connu, ensure_ascii=False, indent=0) + "\n", "utf-8")
    print(f"{vraies} mods avec leurs images, {cartes} avec la carte GitHub, {sum(bool(m.get('adult')) for m in mods)} masqués (adulte)")


if __name__ == "__main__":
    main()
