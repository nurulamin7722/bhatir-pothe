#!/usr/bin/env python3
"""Turn an OpenStreetMap extract (Overpass JSON, `out geom`) and Overture Maps building outlines into
nilphamari.json for the game. The named places are in nilphamari-places.txt beside this file.

Usage: python3 tools/build-nilphamari.py extract.json buildings.json nilphamari.json

buildings.json: one JSON object per line with the outline as GeoJSON in "g", from Overture (DuckDB):
  copy (select ST_AsGeoJSON(geometry) g from read_parquet('s3://overturemaps-us-west-2/release/<RELEASE>/theme=buildings/type=building/*')
        where bbox.xmin<88.8925 and bbox.xmax>88.8395 and bbox.ymin<25.941 and bbox.ymax>25.893) to 'buildings.json' (format json)

Coordinates become decimetres from Kalitola bridge: x to the east, z to the south.
Data (c) OpenStreetMap contributors and Overture Maps Foundation (building outlines from Microsoft, Google
Open Buildings and OpenStreetMap), ODbL. The credit in the game must stay.

Overpass query used for the extract (bbox = south,west,north,east):
  [out:json];( way(BBOX)[highway]; way(BBOX)[building]; way(BBOX)[waterway]; way(BBOX)[natural];
  way(BBOX)[landuse]; way(BBOX)[leisure]; way(BBOX)[railway]; rel(BBOX)[natural]; );out geom;
"""
import base64, json, math, os, struct, sys

LAT0, LON0 = 25.9166776, 88.8657656           # middle of Kalitola bridge
S, W, N, E = 25.8930, 88.8395, 25.9410, 88.8925
KY = 111194.9
KX = KY * math.cos(math.radians(LAT0))
def xz(lat, lon): return round((lon - LON0) * KX * 10), round((LAT0 - lat) * KY * 10)
X0, Z1 = xz(S, W); X1, Z0 = xz(N, E)
inside = lambda p: X0 <= p[0] <= X1 and Z0 <= p[1] <= Z1

CLASS = dict(primary='p', secondary='s', tertiary='t', unclassified='u', residential='r', living_street='r',
             service='v', track='k', path='f', footway='f')
NAMES = {'Nilphamari - Saidpur Highway': 'নীলফামারী-সৈয়দপুর মহাসড়ক', 'নীলফামারী - সৈয়দপুর মহাসড়ক': 'নীলফামারী-সৈয়দপুর মহাসড়ক',
         'Dewan Alamgir Marshal Sarani': 'দেওয়ান আলমগীর মার্শাল সরণি', 'Shahid Ali Hossain Sarak': 'শহীদ আলী হোসেন সড়ক',
         'Gobindopur Road': 'গোবিন্দপুর রোড', 'jummapara goli': 'জুম্মাপাড়া গলি', 'Babupara road': 'বাবুপাড়া রোড',
         'Nilphamari Bazar Road': 'নীলফামারী বাজার রোড', 'Switch Gate Road': 'সুইচ গেট রোড', 'Munshipara Road': 'মুন্সিপাড়া রোড',
         'Debiganj - Nilphamari Highway': 'দেবীগঞ্জ-নীলফামারী মহাসড়ক', 'Jamtola Road': 'জামতলা রোড',
         'Khansama - Nilphamari Rd': 'খানসামা-নীলফামারী রোড', 'নীলফামারী - ডোমার মহাসড়ক': 'নীলফামারী-ডোমার মহাসড়ক'}

HW = dict(p=4.6, s=3.8, t=3.1, u=2.3, r=2, v=1.9, k=1.5, f=1.1)        # road half widths, as in nilphamari.html

def clip(pts):
    """Runs of consecutive points inside the box, each with one point beyond the edge dropped."""
    runs, cur = [], []
    for p in pts:
        if inside(p[-1]): cur.append(p)
        else:
            if len(cur) > 1: runs.append(cur)
            cur = []
    if len(cur) > 1: runs.append(cur)
    return runs

# ---- buildings: where they stand, which side faces the road, what they are ----
class Grid:
    def __init__(s, c): s.c, s.m = c, {}
    def add(s, x0, z0, x1, z1, o):
        for i in range(math.floor(x0 / s.c), math.floor(x1 / s.c) + 1):
            for j in range(math.floor(z0 / s.c), math.floor(z1 / s.c) + 1): s.m.setdefault((i, j), []).append(o)
    def at(s, x, z): return s.m.get((math.floor(x / s.c), math.floor(z / s.c)), ())

def seg_pt(s, x, z):
    ax, az, bx, bz = s[:4]; dx, dz = bx - ax, bz - az; l = dx * dx + dz * dz or 1e-9
    t = max(0, min(1, ((x - ax) * dx + (z - az) * dz) / l)); return ax + dx * t, az + dz * t
def area(p): return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1]))) / 2
def in_poly(p, x, z):
    c = False
    for a, b in zip(p, p[1:] + p[:1]):
        if (a[1] > z) != (b[1] > z) and x < (b[0] - a[0]) * (z - a[1]) / (b[1] - a[1]) + a[0]: c = not c
    return c
def obb(p):
    best = None
    for a, b in zip(p, p[1:] + p[:1]):
        l = math.dist(a, b)
        if l < .3: continue
        ux, uz = (b[0] - a[0]) / l, (b[1] - a[1]) / l
        u = [q[0] * ux + q[1] * uz for q in p]; v = [-q[0] * uz + q[1] * ux for q in p]
        w, d = max(u) - min(u), max(v) - min(v)
        if not best or w * d < best[0]:
            cu, cv = (max(u) + min(u)) / 2, (max(v) + min(v)) / 2
            best = (w * d, cu * ux - cv * uz, cu * uz + cv * ux, w, d, ux, uz)
    return best
def corners(b): # front edge first, front = +n
    x, z, w, d, ry = b['x'], b['z'], b['w'] / 2, b['d'] / 2, b['ry']; c, n = math.cos(ry), math.sin(ry)
    return [(x + a * c + e * n, z - a * n + e * c) for a, e in ((-w, d), (w, d), (w, -d), (-w, -d))]

def read_places():
    P, S, cur = [], [], None
    cur = P
    for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nilphamari-places.txt'), encoding='utf-8'):
        l = l.strip()
        if l.startswith('----'): cur = S
        elif l and l[0] != '#':
            n, k, x, z = (q.strip() for q in l.split('|')); cur.append(dict(n=n, k=k, x=float(x), z=float(z)))
    return P, S

# model size (width, depth) and the scales allowed, for landmarks that replace the plain building
MODEL = dict(mosque=(9.4, 7.4, .7, 1.5), temple=(7.5, 8, .65, 1.25), minar=(10, 6.4, 1, 1), kuthi=(12.6, 8.4, 1, 1.2), cinema=(13.4, 10.5, 1, 1.5),
             bus=(17, 11, 1, 1), market=(17, 9, 1, 1), fuel=(12, 10, 1, 1))
BIZ = dict(food=22, med=22, bank=22, shop=26, cloth=26, tech=24, motor=22, work=0, office=0)

def buildings(bsrc, nodes, roads, water, lines, rail, town):
    RG, WG, AG = Grid(40), Grid(40), Grid(40)
    N = [(nodes[i] / 10, nodes[i + 1] / 10) for i in range(0, len(nodes), 2)]
    for c, _, _, ids in roads:
        for a, b in zip(ids, ids[1:]):
            (ax, az), (bx, bz) = N[a], N[b]
            RG.add(min(ax, bx) - 45, min(az, bz) - 45, max(ax, bx) + 45, max(az, bz) + 45, (ax, az, bx, bz, HW[c], c))
    for w, l in [*lines, *((4, r) for r in rail)]:
        q = [(l[i] / 10, l[i + 1] / 10) for i in range(0, len(l), 2)]
        for (ax, az), (bx, bz) in zip(q, q[1:]): WG.add(min(ax, bx) - 16, min(az, bz) - 16, max(ax, bx) + 16, max(az, bz) + 16, (ax, az, bx, bz, w / 2 + 1))
    pol = lambda l: [(l[i] / 10, l[i + 1] / 10) for i in range(0, len(l), 2)]
    for g, ls in ((WG, water), (AG, town)):
        for l in ls:
            p = pol(l); xs, zs = [a[0] for a in p], [a[1] for a in p]; g.add(min(xs), min(zs), max(xs), max(zs), p)
    def road(x, z, big=False):
        best = None
        for s in RG.at(x, z):
            if big and s[5] in 'kf': continue
            q = seg_pt(s, x, z); e = math.dist(q, (x, z)) - s[4]
            if best is None or e < best[0]: best = (e, q[0], q[1], s[5])
        return best or (99, x, z + 50, '')
    wet = lambda x, z: any(in_poly(o, x, z) if isinstance(o, list) else math.dist(seg_pt(o, x, z), (x, z)) < o[4] for o in WG.at(x, z))
    in_town = lambda x, z: any(in_poly(p, x, z) for p in AG.at(x, z))
    P, SG = read_places()
    B, BG, gone = [], Grid(40), [0, 0]
    for line in open(bsrc, encoding='utf-8'):
        g = json.loads(line)['g']; g = json.loads(g) if isinstance(g, str) else g
        for r in ([g['coordinates'][0]] if g['type'] == 'Polygon' else [c[0] for c in g['coordinates']]):
            p = [((x - LON0) * KX, (LAT0 - y) * KY) for x, y in r[:-1]]
            if not all(X0 / 10 + 8 < a < X1 / 10 - 8 and Z0 / 10 + 8 < b < Z1 / 10 - 8 for a, b in p): continue
            A = area(p)
            if A < 7 or len(p) < 3: continue
            _, cx, cz, w, d, ux, uz = obb(p)
            if wet(cx, cz): gone[0] += 1; continue
            # turn the box so that its front looks at the nearest road
            e = road(cx, cz, True); fx, fz = e[1] - cx, e[2] - cz; l = math.hypot(fx, fz) or 1
            opts = [(-uz, ux, w, d), (uz, -ux, w, d), (ux, uz, d, w), (-ux, -uz, d, w)]
            nx, nz, w, d = max(opts, key=lambda o: (o[0] * fx + o[1] * fz) / l + (.25 if o[2] >= o[3] else 0))
            b = dict(x=cx, z=cz, w=w, d=d, ry=math.atan2(nx, nz), A=A, p=p if A > 90 and A < .84 * w * d else None, rc=e[3])
            # outlines from pictures are a few metres off: move what stands on the road back, or make it shallower
            ok = False
            for _ in range(6):
                c = b['p'] or corners(b); pts = c + [((a[0] + q[0]) / 2, (a[1] + q[1]) / 2) for a, q in zip(c, c[1:] + c[:1])]
                worst = min(((road(*q), q) for q in pts), key=lambda t: t[0][0])
                if worst[0][0] >= .5: ok = True; break
                (dist, rx, rz, _), q = worst; need = .6 - dist
                vx, vz = b['x'] - rx, b['z'] - rz; l = math.hypot(vx, vz) or 1; vx, vz = vx / l, vz / l
                if not b['p'] and b['d'] - need > 3.2 and need < b['d'] * .3:
                    b['d'] -= need; b['x'] -= math.sin(b['ry']) * need / 2; b['z'] -= math.cos(b['ry']) * need / 2
                elif b['p'] and need < 7: b['p'] = [(a + (vx * (.7 - road(a, c2)[0]) if road(a, c2)[0] < .6 else 0), c2 + (vz * (.7 - road(a, c2)[0]) if road(a, c2)[0] < .6 else 0)) for a, c2 in b['p']]
                elif need < 5: b['x'] += vx * need; b['z'] += vz * need
                else: break
            if not ok: gone[1] += 1; continue
            B.append(b); r0 = math.hypot(w, d) / 2 + 1; BG.add(b['x'] - r0, b['z'] - r0, b['x'] + r0, b['z'] + r0, b)
    def bdist(b, x, z):
        p = b['p'] or corners(b)
        return 0 if in_poly(p, x, z) else min(math.dist(seg_pt((*a, *c), x, z), (x, z)) for a, c in zip(p, p[1:] + p[:1]))
    def near(x, z, r):
        seen = {}
        for i in range(-1, 2):
            for j in range(-1, 2):
                for b in BG.at(x + i * 40, z + j * 40):
                    if 'off' not in b and id(b) not in seen:
                        e = bdist(b, x, z)
                        if e <= r: seen[id(b)] = (e, len(seen), b)
        return sorted(seen.values(), key=lambda t: t[:2])
    places = []
    for q in P:
        x, z, ry, sc, geo = q['x'], q['z'], 0, 1, 0
        if q['k'] in MODEL:
            mw, md, lo, hi = MODEL[q['k']]; n = near(x, z, 14) if q['k'] not in ('market', 'bus', 'fuel', 'minar') else []
            n = [t for t in n if t[2]['A'] > 25]; e = road(x, z, True); geo = 1
            if n: b = n[0][2]; b['off'] = 1; x, z, ry = b['x'], b['z'], b['ry']; sc = max(lo, min(hi, min(b['w'] / mw, b['d'] / md) if b['w'] < 40 else 1.3))
            else: ry = math.atan2(e[1] - x, e[2] - z)
            R = (md / 2 if q['k'] in ('market', 'bus', 'fuel') else max(mw, md) / 2) * sc
            for _ in range(40):                      # off the road and out of the water
                e = road(x, z)
                if e[0] < R + .6: v = math.hypot(x - e[1], z - e[2]) or 1; x += (x - e[1]) / v * .7; z += (z - e[2]) / v * .7
                else: break
            if not n: e = road(x, z, True); ry = math.atan2(e[1] - x, e[2] - z)
            m = dict(x=x, z=z, w=mw * sc + 1, d=md * sc + 1, ry=ry); mc = corners(m)
            for _, _, b in near(x, z, 16):
                c = b['p'] or corners(b)
                if any(in_poly(mc, *a) for a in c) or any(in_poly(c, *a) for a in mc + [(x, z)]): b['off'] = 1
        elif q['k'] == 'field':
            for _, _, b in near(x, z, 34): b['off'] = 1
        places.append([q['n'], q['k'], round(x * 10), round(z * 10), round(ry * 100), round(sc * 100), geo])
    # shops: only beside a known shop or market
    G2 = Grid(40)
    for q in [*SG, *P]:
        r = BIZ.get(q['k'], 0) or (48 if q['k'] in ('market', 'plaza') else 0)
        if r: G2.add(q['x'] - r, q['z'] - r, q['x'] + r, q['z'] + r, (q['x'], q['z'], r))
    def front(b):
        if not b['p']: c = corners(b); return c[0], c[1]
        c = b['p']; E = [(a, e) for a, e in zip(c, c[1:] + c[:1]) if math.dist(a, e) > 3] or [(c[0], c[1])]
        a, e = min(E, key=lambda t: sum(road(*u, True)[0] for u in (t[0], t[1], ((t[0][0] + t[1][0]) / 2, (t[0][1] + t[1][1]) / 2))))
        n = (e[1] - a[1], -(e[0] - a[0])); m = ((a[0] + e[0]) / 2, (a[1] + e[1]) / 2); l = math.hypot(*n) or 1
        return (e, a) if in_poly(c, m[0] + n[0] / l * .3, m[1] + n[1] / l * .3) else (a, e)
    for b in B:
        a, c = front(b); m = ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2); b['fr'] = (a, c); e = road(*m, True)
        b['shop'] = e[0] < 9 and e[3] in 'pstur' and any(math.dist(m, o[:2]) < o[2] for o in G2.at(*m)); b['town'] = in_town(b['x'], b['z'])
    # name boards on the real buildings; plain landmarks (schools, offices) get one too
    signs = []
    for q in [*SG, *(p for p in P if p['k'] in ('school', 'gov', 'hospital', 'plaza'))]:
        big = q in P; n = [t for t in near(q['x'], q['z'], 45 if big else 26) if big or t[2]['A'] > 9]
        if not n: print('  no building for', q['n'].encode('unicode_escape').decode()[:40] if 0 else q['n']); continue
        b = max(n, key=lambda t: min(t[2]['A'], 300) / (12 + t[0]))[2] if big else min(n, key=lambda t: t[0] + (0 if road(*[(u + v) / 2 for u, v in zip(*t[2]['fr'])], True)[0] < 9 else 12) + (6 if t[2].get('lv', 0) > 2 else 0))[2]
        (ax, az), (cx, cz) = b['fr']; L = math.dist((ax, az), (cx, cz)); ux, uz = (cx - ax) / L, (cz - az) / L; W = min(L * .92, 7.5 if big else 5.2)
        t = max(W / 2, min(L - W / 2, (q['x'] - ax) * ux + (q['z'] - az) * uz)) if not big else L / 2; lv = 0; taken = b.setdefault('tk', [])
        for lv in range(0, 4):
            free = [u for u in [t] + [W / 2 + k * .5 for k in range(int((L - W) / .5) + 1)] if all(o[0] != lv or abs(o[1] - u) > (o[2] + W) / 2 + .1 for o in taken)]
            if free: t = min(free, key=lambda u: abs(u - t)); break
        taken.append((lv, t, W)); b['lv'] = max(b.get('lv', 0), lv + 1)
        if q['k'] in BIZ and BIZ[q['k']]: b['shop'] = True
        nx, nz = -uz, ux
        if in_poly(b['p'] or corners(b), (ax + cx) / 2 + nx * .3, (az + cz) / 2 + nz * .3): nx, nz = -nx, -nz
        signs.append([q['n'], 'place' if big else q['k'], round((ax + ux * t) * 10), round((az + uz * t) * 10), round(math.atan2(nx, nz) * 100), round(W * 10), lv])
        b['sg'] = max(b.get('sg', 0), lv + 1)
        if big and not q.get('geo'):
            i = P.index(q); places[i][2:5] = [round(b['x'] * 10), round(b['z'] * 10), round(b['ry'] * 100)]
    boxes, polys = [], []
    for b in B:
        if 'off' in b: continue
        # low 4 bits: 0 shed, 1 village house, 2 town house, 3 shop, 4 big block, 5 big block with shops; high 4 bits: least number of floors
        A = b['w'] * b['d']; big = A > 115 or max(b['w'], b['d']) > 16 or b.get('sg', 0) > 0
        k = (5 if big or b['town'] and A > 70 else 3) if b['shop'] else 4 if big else 0 if A < 15 else 2 if b['town'] else 1
        fl = b.get('sg', 0)
        if not b['p'] and max(b['w'], b['d']) > 63: b['p'] = corners(b)
        if b['p']: polys.append([1 if b['shop'] else 0, fl, *(round(v * 10) for a in b['p'] for v in a)])
        else: boxes.append((round(b['x'] * 10), round(b['z'] * 10), min(255, round(b['w'] * 4)) if b['w'] < 63 else 255, min(255, round(b['d'] * 4)), round(b['ry'] / math.tau * 256) % 256, k | min(fl, 15) << 4))
    print('  in water', gone[0], 'on a road', gone[1], 'shops', sum(b['shop'] for b in B), 'kinds', [sum(1 for b in boxes if b[5] & 15 == k) for k in range(6)])
    return boxes, polys, places, signs

def main(src, bsrc, dst):
    els = json.load(open(src, encoding='utf-8'))['elements']
    nodes, index, roads, water, lines, rail, bld, town = [], {}, [], [], [], [], [], []
    names = []
    def nid(osm, p):
        if osm not in index: index[osm] = len(nodes) // 2; nodes.extend(p)
        return index[osm]
    flat = lambda ps: [c for p in ps for c in p]
    def ring(g):
        ps = [xz(a['lat'], a['lon']) for a in g]
        if ps[0] == ps[-1]: ps = ps[:-1]
        return ps
    seen = set()
    for e in els:
        if e['type'] != 'way' or e['id'] in seen: continue
        seen.add(e['id']); t = e.get('tags', {}); g = e['geometry']
        pts = [(n, xz(a['lat'], a['lon'])) for n, a in zip(e['nodes'], g)]
        if t.get('highway') in CLASS:
            nm = t.get('name', ''); nm = NAMES.get(nm, '')
            if nm and nm not in names: names.append(nm)
            for run in clip(pts):
                roads.append([CLASS[t['highway']], names.index(nm) if nm else -1, 1 if 'bridge' in t else 0, [nid(n, p) for n, p in run]])
        elif t.get('railway') == 'rail':
            for run in clip(pts): rail.append(flat(p for _, p in run))
        elif t.get('waterway') in ('river', 'canal', 'drain'):
            w = {'river': 16, 'canal': 10, 'drain': 5}[t['waterway']]
            if t.get('width') == '35': w = 24     # the bridge over it is 25 m long
            for run in clip(pts): lines.append([w, flat(p for _, p in run)])
        elif g[0] == g[-1] and len(g) > 3:
            ps = ring(g)
            if not any(map(inside, ps)): continue
            if 'building' in t: continue          # Overture has these too
            if t.get('natural') == 'water' or t.get('landuse') == 'basin': water.append(flat(ps))
            elif t.get('landuse') in ('residential', 'industrial', 'commercial', 'retail', 'military'): town.append(flat(ps))
    for e in els:                                   # ponds stored as multipolygons: join the outer ways
        if e['type'] == 'relation' and e.get('tags', {}).get('natural') == 'water':
            parts = [[xz(a['lat'], a['lon']) for a in m['geometry']] for m in e['members'] if m.get('role') == 'outer' and m.get('geometry')]
            r = parts.pop(0)
            while parts:
                i = next((i for i, q in enumerate(parts) if r[-1] in (q[0], q[-1])), None)
                if i is None: break
                q = parts.pop(i); r += (q if q[0] == r[-1] else q[::-1])[1:]
            if len(r) > 3: water.append(flat(r[:-1] if r[0] == r[-1] else r))
    boxes, bld, places, signs = buildings(bsrc, nodes, roads, water, lines, rail, town)
    raw = b''.join(struct.pack('<hhBBBB', *b) for b in boxes)
    out = dict(box=[X0, Z0, X1, Z1], names=names, nodes=nodes, roads=roads, water=water, lines=lines, rail=rail, town=town,
               boxes=base64.b64encode(raw).decode(), bld=bld, places=places, signs=signs)
    json.dump(out, open(dst, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    km = sum(math.dist(nodes[2*a:2*a+2], nodes[2*b:2*b+2]) for r in roads for a, b in zip(r[3], r[3][1:])) / 1e4
    print(f'{km:.1f} km of road, {len(roads)} roads, {len(nodes)//2} nodes, {len(boxes)}+{len(bld)} buildings, {len(places)} places, {len(signs)} signs, {len(water)} ponds, {len(lines)} rivers/canals, {len(rail)} rail, box {[v/10 for v in out["box"]]}')

main(*sys.argv[1:4])
