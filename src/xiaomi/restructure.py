"""
HyperOS-wcreator - changer la liste des styles d'un cadran Xiaomi.

`restructure(data, plan)` reconstruit un resource.bin avec d'autres thèmes :
chaque entrée du plan reprend un thème d'origine (`src`), sous un nom et avec
l'indicateur d'écran de veille voulus. Un même thème peut être repris plusieurs
fois (deuxième style copié du premier) ou omis (pas d'écran de veille).

Les blocs communs (images, listes, données, groupes, miniatures, traductions)
sont partagés comme dans les cadrans officiels ; les dispositions, propres à
chaque thème, sont dupliquées. Le fichier est ensuite remis dans l'ordre
officiel des blocs par FaceBin.build_with.
"""

import struct

from xiaomi.binface import FaceBin, RECORD_SIZE, THEME_NAME_SIZE


def restructure(data: bytes, plan) -> bytes:
    """plan : liste de dict(src=indice du thème d'origine, name=str, aod=bool)."""
    fb = FaceBin(data)
    d = fb.data
    tbs, npairs = fb.theme_block_size, fb.pair_count
    n = len(plan)
    if not 0 < n < 256:
        raise ValueError("nombre de styles invalide")

    out = bytearray(d[:fb.themes_start])
    out[0x1C] = n
    themes_pos = len(out)
    out += bytes(tbs * n)

    recs = {}                                   # (thème d'origine, table) -> [Record]
    for r in fb.records:
        recs.setdefault((r.theme, r.pair), []).append(r)
    for lst in recs.values():
        lst.sort(key=lambda r: r.pos)

    tables_pos = len(out)
    table_at = {}                               # (nouveau thème, table) -> position
    for t, p in enumerate(plan):
        for k in range(npairs):
            table_at[(t, k)] = len(out)
            out += bytes(RECORD_SIZE * len(recs.get((p["src"], k), [])))
    assert tables_pos <= len(out)

    # blocs nécessaires : partagés (dans l'ordre d'origine) et dispositions copiées par thème
    need = set()
    prev = fb._u32(0x20)
    toff, tsize = fb._u32(0x74), fb._u32(0x78)
    if prev:
        need.add(prev)
    if toff and tsize:
        need.add(toff)
    for p in plan:
        src = fb.themes[p["src"]]
        if src.preview:
            need.add(src.preview)
        for k in range(1, npairs):
            need.update(r.offset for r in recs.get((p["src"], k), []))

    copies = {}                                  # (nouveau thème, offset) -> position
    for t, p in enumerate(plan):
        for r in recs.get((p["src"], 0), []):
            copies[(t, r.offset)] = len(out)
            out.extend(d[r.offset:r.offset + r.size])
    shared = {}
    for off in sorted(need):
        shared[off] = len(out)
        out.extend(d[off:off + fb.blocks[off].size])

    if prev:
        struct.pack_into("<I", out, 0x20, shared[prev])
    if toff and tsize:
        struct.pack_into("<I", out, 0x74, shared[toff])

    for t, p in enumerate(plan):
        src = fb.themes[p["src"]]
        pos = themes_pos + t * tbs
        out[pos:pos + tbs] = d[src.pos:src.pos + tbs]
        struct.pack_into("<I", out, pos + 4, shared[src.preview] if src.preview else 0)
        for k in range(npairs):
            lst = recs.get((p["src"], k), [])
            struct.pack_into("<II", out, pos + 8 + 8 * k, len(lst), table_at[(t, k)] if lst else 0)
            for i, r in enumerate(lst):
                boff = copies[(t, r.offset)] if k == 0 else shared[r.offset]
                struct.pack_into("<IIII", out, table_at[(t, k)] + RECORD_SIZE * i,
                                 (r.rtype << 24) | r.ident, 0, boff, r.size)
        npos = pos + 8 + 8 * npairs
        name = p.get("name", src.name).encode("utf-8")[:THEME_NAME_SIZE - 1]
        out[npos:npos + THEME_NAME_SIZE] = name.ljust(THEME_NAME_SIZE, b"\0")
        struct.pack_into("<I", out, pos + tbs - 4, 1 if p.get("aod", src.is_aod) else 0)

    return FaceBin(bytes(out)).build_with(force=True)
